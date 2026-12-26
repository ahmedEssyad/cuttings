"""The ImageSearch class: one Chrome, a search per keyword, downloads in rank order."""

import datetime
import json
import os
import sys

from cuttings.search.images import cli, files, result_pages, search_page, search_urls


class ImageSearch(search_page.BrowserMixin, search_urls.SearchUrlMixin, files.FilesMixin, result_pages.ResultsMixin):
    # Optional check for every address downloaded from, including redirects: a function that
    # returns why an address is refused, or None. The MCP server sets it to keep downloads off
    # local files and private networks; the command-line tool leaves it off.
    url_guard = None

    def __init__(self):
        pass

    # Sanitize filename by removing illegal characters
    def sanitize_filename(self, filename):
        # Remove or replace illegal characters for file/directory names
        # Windows: < > : " / \ | ? *
        # Unix/Linux: /
        illegal_chars = '<>:"/\\|?*'
        for char in illegal_chars:
            filename = filename.replace(char, '_')
        # Also remove leading/trailing spaces and dots (problematic on Windows)
        filename = filename.strip('. ')
        return filename

    # Open a Google search page. Returns False if Google answered with a CAPTCHA that
    # was not solved (in a visible browser the user gets the chance to solve it).
    # Seconds given to a Google results page after it has loaded. results_ready(browser), when set (the MCP
    # server sets it), ends that wait as soon as the results are there: measured, Google's Images, Videos
    # and Short videos pages hold all their first results when loading ends, so the fixed wait was lost time.
    SEARCH_SETTLE = 3
    results_ready = None

    # Bulk Download
    def download(self,arguments):
        paths_agg = {}
        # a config file can hold several records (searches); otherwise run the given arguments
        if arguments.get('config_file'):
            records = []
            with open(arguments['config_file']) as f:
                json_file = json.load(f)
            for record in json_file['Records']:
                rec = dict((i, None) for i in cli.args_list)
                rec.update(record)
                records.append(rec)
        else:
            records = [arguments]

        total_errors = 0
        for rec in records:
            paths, errors = self.download_executor(rec)
            paths_agg.update(paths)
            if not rec["silent_mode"] and rec['print_paths']:
                print(paths)
            total_errors = total_errors + errors
        return paths_agg, total_errors

    def download_executor(self,arguments):
        paths = {}
        errorCount = None
        for arg in cli.args_list:
            if arg not in arguments:
                arguments[arg] = None
        ######Initialization and Validation of user arguments
        if arguments['keywords']:
            search_keyword = [str(item).strip() for item in arguments['keywords'].split(',')]

        if arguments['keywords_from_file']:
            search_keyword = self.keywords_from_file(arguments['keywords_from_file'])

        # both time and time range should not be allowed in the same query
        if arguments['time'] and arguments['time_range']:
            raise ValueError('Either time or time range should be used in a query. Both cannot be used at the same time.')

        # both time and time range should not be allowed in the same query
        if arguments['size'] and arguments['exact_size']:
            raise ValueError('Either "size" or "exact_size" should be used in a query. Both cannot be used at the same time.')

        # both image directory and no image directory should not be allowed in the same query
        if arguments['image_directory'] and arguments['no_directory']:
            raise ValueError('You can either specify image directory or specify no image directory, not both!')

        # Additional words added to keywords
        if arguments['suffix_keywords']:
            suffix_keywords = [" " + str(sk) for sk in arguments['suffix_keywords'].split(',')]
        else:
            suffix_keywords = ['']

        # Additional words added to keywords
        if arguments['prefix_keywords']:
            prefix_keywords = [str(sk) + " " for sk in arguments['prefix_keywords'].split(',')]
        else:
            prefix_keywords = ['']

        # Setting limit on number of images to be downloaded
        if arguments['limit']:
            limit = int(arguments['limit'])
        else:
            limit = 100

        if arguments['url']:
            current_time = str(datetime.datetime.now()).split('.')[0]
            search_keyword = [current_time.replace(":", "_")]

        if arguments['similar_images']:
            current_time = str(datetime.datetime.now()).split('.')[0]
            search_keyword = [current_time.replace(":", "_")]

        # If single_image or url argument not present then keywords is mandatory argument
        if arguments['single_image'] is None and arguments['url'] is None and arguments['similar_images'] is None and \
                        arguments['keywords'] is None and arguments['keywords_from_file'] is None:
            print('-------------------------------\n'
                  'Uh oh! Keywords is a required argument \n\n'
                  'Please refer to the documentation on guide to writing queries \n'
                  'https://github.com/ahmedEssyad/cuttings#examples'
                  '\n\nexiting!\n'
                  '-------------------------------')
            sys.exit(2)

        # If this argument is present, set the custom output directory
        if arguments['output_directory']:
            main_directory = arguments['output_directory']
        else:
            main_directory = "downloads"

        # Proxy settings: used for the image downloads here and passed to Chrome for the
        # search. (Setting the http_proxy environment variables instead also sent Selenium's
        # own local connection to chromedriver through the proxy, which broke it.)
        self.proxy = arguments['proxy']
            ######Initialization Complete
        # one Chrome window is opened for the first search and reused for every other one
        self._browser = None
        try:
            return self._search_and_download(arguments, prefix_keywords, suffix_keywords, search_keyword,
                                             limit, main_directory)
        finally:
            if self._browser is not None:
                self._browser.quit()
                self._browser = None

    def _shared_browser(self,arguments):
        if getattr(self, '_browser', None) is None:
            self._browser = self.start_browser(arguments['chromedriver'], arguments['show_browser'],
                                               arguments['chrome_profile'], arguments['proxy'],
                                               arguments['language'])
        return self._browser

    # How many image links to load before scrolling can stop: enough for the limit, the
    # offset and the images skipped as already downloaded, plus a margin for failures
    def _links_wanted(self,arguments,limit,folder):
        wanted = limit + (int(arguments['offset']) if arguments['offset'] else 0)
        if not arguments['redownload']:
            wanted += len(self.load_download_record(folder))
        return int(wanted * 1.5) + 10

    def _search_and_download(self,arguments,prefix_keywords,suffix_keywords,search_keyword,limit,main_directory):
        paths = {}
        errorCount = None
        total_errors = 0
        for pky in prefix_keywords:                 # 1.for every prefix keywords
            for sky in suffix_keywords:             # 2.for every suffix keywords
                i = 0
                while i < len(search_keyword):      # 3.for every main keyword
                    iteration = "\n" + "Item no.: " + str(i + 1) + " -->" + " Item name = " + (pky) + (search_keyword[i]) + (sky)
                    if not arguments["silent_mode"]:
                        print(iteration)
                        print("Evaluating...")
                    else:
                        print("Downloading images for: " + (pky) + (search_keyword[i]) + (sky) + " ...")
                    search_term = pky + search_keyword[i] + sky

                    if arguments['image_directory']:
                        dir_name = arguments['image_directory']
                    elif arguments['no_directory']:
                        dir_name = ''
                    else:
                        dir_name = self.sanitize_filename(search_term + ('-' + arguments['color'] if arguments['color'] else ''))   #sub-directory

                    if not arguments["no_download"]:
                        self.create_directories(main_directory,dir_name,arguments['thumbnail'],arguments['thumbnail_only'])     #create directories in OS

                    params = self.build_url_parameters(arguments)     #building URL with params

                    url = self.build_search_url(search_term,params,arguments['url'],arguments['similar_images'],arguments['specific_site'],arguments['safe_search'])      #building main search url

                    # Google Images now requires JavaScript, always use Selenium
                    raw_html = self.download_extended_page(url,arguments['chromedriver'],arguments['show_browser'],arguments['chrome_profile'],arguments['captcha_timeout'] or 300,arguments['proxy'],self._links_wanted(arguments,limit,os.path.join(main_directory,dir_name)),self._shared_browser(arguments))

                    if not arguments["silent_mode"]:
                        if arguments['no_download']:
                            print("Getting URLs without downloading images...")
                        else:
                            print("Starting Download...")
                    items,errorCount,abs_path = self._get_all_items(raw_html,main_directory,dir_name,limit,arguments)    #get all image items and download images
                    paths[pky + search_keyword[i] + sky] = abs_path

                    #dumps into a json file
                    if arguments['extract_metadata']:
                        try:
                            if not os.path.exists("logs"):
                                os.makedirs("logs")
                        except OSError as e:
                            print(e)
                        json_file = open("logs/"+self.sanitize_filename(search_keyword[i])+".json", "w")
                        json.dump(items, json_file, indent=4, sort_keys=True)
                        json_file.close()

                    #Related images
                    if arguments['related_images']:
                        print("\nGetting list of related keywords...this may take a few moments")
                        tabs = self.get_all_tabs(raw_html)
                        if not tabs:
                            print("No related searches were found on the results page.")
                        for key, value in tabs.items():
                            final_search_term = (search_term + " - " + key)
                            related_dir_name = self.sanitize_filename(final_search_term)
                            print("\nNow Downloading - " + final_search_term)
                            # Always use Selenium for modern Google Images
                            new_raw_html = self.download_extended_page(value,arguments['chromedriver'],arguments['show_browser'],arguments['chrome_profile'],arguments['captcha_timeout'] or 300,arguments['proxy'],self._links_wanted(arguments,limit,os.path.join(main_directory,related_dir_name)),self._shared_browser(arguments))
                            self.create_directories(main_directory, related_dir_name,arguments['thumbnail'],arguments['thumbnail_only'])
                            self._get_all_items(new_raw_html, main_directory, related_dir_name, limit,arguments)

                    i += 1
                    total_errors = total_errors + errorCount
                    if not arguments["silent_mode"]:
                        print("\nErrors: " + str(errorCount) + "\n")
        return paths, total_errors
