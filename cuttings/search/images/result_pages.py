"""Reading the results page: full-size addresses and candidates in rank order."""

import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

from cuttings.search.images import listed_results


class ResultsMixin:
    """Reading the results page: full-size addresses and candidates in rank order."""

    # Download Image thumbnails
    def download_image_thumbnail(self,image_url,main_directory,dir_name,return_image_name,print_urls,socket_timeout,print_size,no_download,save_source,img_src,ignore_urls,user_agent=None):
        if print_urls or no_download:
            print("Image URL: " + image_url)
        if no_download:
            return "success","Printed url without downloading"
        folder = os.path.join(main_directory, dir_name + " - thumbnail")
        status, message, temp_path = self.fetch_to_file(image_url, folder, user_agent, socket_timeout, what="thumbnail")
        if status != 'success':
            return 'fail', message
        path = os.path.join(folder, return_image_name)
        try:
            if hasattr(os, 'replace'):
                os.replace(temp_path, path)
            else:
                os.rename(temp_path, path)
            if save_source:
                with open(os.path.join(main_directory, save_source + ".txt"), 'a') as list_file:
                    list_file.write(path + '\t' + img_src + '\n')
        except (OSError, IOError) as e:
            self.remove_file(temp_path)
            return 'fail', "OSError on an image...trying next one... Error: " + str(e)
        if print_size:
            print("Image Size: " + str(self.file_size(path)))
        return 'success', "Completed Image Thumbnail ====> " + return_image_name

    # Download Images
    def download_image(self,image_url,image_format,main_directory,dir_name,count,print_urls,socket_timeout,prefix,print_size,no_numbering,no_download,save_source,img_src,silent_mode,thumbnail_only,format,ignore_urls,user_agent=None,max_size=None):
        if not silent_mode:
            if print_urls or no_download:
                print("Image URL: " + image_url)
        early_result = self.pre_download_check(image_url, image_format, format, ignore_urls, thumbnail_only, no_download)
        if early_result:
            return early_result
        status, message, temp_path = self.fetch_to_file(image_url, os.path.join(main_directory, dir_name),
                                                        user_agent, socket_timeout, max_size)
        if status != 'success':
            return status, message, '', ''
        result = self.store_image(temp_path, main_directory, dir_name, self.clean_image_name(image_url, image_format),
                                  count, prefix, no_numbering, save_source, img_src)
        if result[0] == 'success' and print_size and not silent_mode:
            print("Image Size: " + str(self.file_size(result[3])))
        return result

    # Google embeds image links in JavaScript strings, where characters such as '=' and '&'
    # are written as \u003d and \u0026. Decode them, or servers receive a garbled URL.
    def decode_js_escapes(self, text):
        return re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), text)

    # Finding 'Next Image' from the given raw page (Updated for new Google Images)
    def _get_next_item(self,s):
        # Try new Google Images format first (JSON in scripts)
        # Look for image URLs in the modern format
        patterns = [
            # Pattern 1: Direct URLs in quotes
            r'\["(https://[^"]+\.(?:jpg|jpeg|png|webp|gif)[^"]*?)"',
            # Pattern 2: Inside data structures
            r'"ou":"(https://[^"]+\.(?:jpg|jpeg|png|webp|gif)[^"]*?)"',
        ]

        for pattern in patterns:
            match = re.search(pattern, s, re.IGNORECASE)
            if match:
                image_url = self.decode_js_escapes(match.group(1))
                # Build a simple object structure
                final_object = {
                    'ou': image_url,  # original URL
                    'ity': '',  # format will be extracted from URL
                    'oh': '',   # height
                    'ow': '',   # width
                    'pt': '',   # title
                    'rh': '',   # host
                    'ru': '',   # referrer URL
                    'tu': ''    # thumbnail URL
                }

                # Try to extract more metadata if available around this match
                context_start = max(0, match.start() - 1000)
                context_end = min(len(s), match.end() + 1000)
                context = s[context_start:context_end]

                # Try to find associated metadata
                try:
                    # Look for dimensions
                    dims_match = re.search(r'"ow":(\d+),"oh":(\d+)', context)
                    if dims_match:
                        final_object['ow'] = dims_match.group(1)
                        final_object['oh'] = dims_match.group(2)

                    # Look for thumbnail
                    thumb_match = re.search(r'"tu":"(https://[^"]+)"', context)
                    if thumb_match:
                        final_object['tu'] = self.decode_js_escapes(thumb_match.group(1))

                    # Look for title/description
                    title_match = re.search(r'"pt":"([^"]+)"', context)
                    if title_match:
                        final_object['pt'] = self.decode_js_escapes(title_match.group(1))

                    # Look for source
                    source_match = re.search(r'"ru":"(https://[^"]+)"', context)
                    if source_match:
                        final_object['ru'] = self.decode_js_escapes(source_match.group(1))
                        # Extract host from source URL
                        host_match = re.search(r'https?://([^/]+)', final_object['ru'])
                        if host_match:
                            final_object['rh'] = host_match.group(1)

                    # Extract format from URL
                    format_match = re.search(r'\.([a-zA-Z]+)(?:\?|$)', image_url)
                    if format_match:
                        final_object['ity'] = format_match.group(1).lower()
                except:
                    pass

                return final_object, match.end()

        # If no matches found with new patterns, return no links
        return "no_links", 0

    # Every image found on a results page, in search-rank order, without duplicates
    def _get_candidates(self,page):
        listed = listed_results.candidates(page, self.decode_js_escapes)
        if listed:
            return listed
        candidates, seen = [], set()
        while True:
            object, end_content = self._get_next_item(page)
            if object == "no_links":
                break
            page = page[end_content:]
            if object == "":
                continue
            object = self.format_object(object)
            if object['image_link'] in seen:
                continue
            seen.add(object['image_link'])
            candidates.append(object)
        return candidates

    # Download step that can run in a worker thread: checks, then fetch to a temp file
    def _fetch_candidate(self,object,folder,arguments,max_size):
        early_result = self.pre_download_check(object['image_link'], object['image_format'], arguments['format'],
                                               arguments['ignore_urls'], arguments['thumbnail_only'], arguments['no_download'])
        if early_result:
            return 'done', early_result
        fetched = self.fetch_to_file(object['image_link'], folder, arguments['user_agent'],
                                     arguments['socket_timeout'], max_size)
        if arguments['delay']:
            time.sleep(float(arguments['delay']))
        return 'fetched', fetched

    # Download images from a results page. With --threads several images are fetched at
    # once; they are still numbered in search-rank order.
    def _get_all_items(self,page,main_directory,dir_name,limit,arguments):
        items = []
        abs_path = []
        errorCount = 0
        silent = arguments['silent_mode']
        folder = os.path.join(main_directory, dir_name)
        downloading = not (arguments['no_download'] or arguments['thumbnail_only'])

        candidates = self._get_candidates(page)
        offset = int(arguments['offset']) if arguments['offset'] else 0
        if offset > 1:
            candidates = candidates[offset - 1:]

        # skip images this folder already got in an earlier run
        if downloading and not arguments['redownload']:
            record = self.load_download_record(folder)
            if record:
                found = len(candidates)
                candidates = [c for c in candidates if c['image_link'] not in record]
                if found - len(candidates) and not silent:
                    print("Skipping %d images already downloaded to this folder "
                          "(use --redownload to download them again)." % (found - len(candidates)))

        # continue the numbering after images already in the folder instead of overwriting them
        number = max(offset, 1)
        if downloading and not arguments['no_numbering']:
            number = max(number, self.next_free_number(folder, arguments['prefix']))

        max_size = float(arguments['max_size']) * 1024 * 1024 if arguments['max_size'] else None
        threads = max(1, int(arguments['threads'] or 1))
        pool = ThreadPoolExecutor(max_workers=threads) if threads > 1 else None
        fetch = lambda object: self._fetch_candidate(object, folder, arguments, max_size)

        successes = 0
        position = 0
        try:
            while successes < limit and position < len(candidates):
                # fetch as many as are still needed (one at a time without threads);
                # failures are made up for in the next round
                size = limit - successes if pool else 1
                batch = candidates[position:position + size]
                position += len(batch)
                results = pool.map(fetch, batch) if pool else map(fetch, batch)
                for object, (kind, result) in zip(batch, results):
                    if arguments['metadata'] and not silent:
                        print("\nImage Metadata: " + str(object))
                    if not silent and (arguments['print_urls'] or arguments['no_download']):
                        print("Image URL: " + object['image_link'])
                    if kind == 'done':
                        download_status, download_message, return_image_name, absolute_path = result
                    else:
                        download_status, download_message, temp_path = result
                        return_image_name, absolute_path = '', ''
                        if download_status == 'success':
                            image_name = self.clean_image_name(object['image_link'], object['image_format'])
                            download_status, download_message, return_image_name, absolute_path = self.store_image(
                                temp_path, main_directory, dir_name, image_name, number, arguments['prefix'],
                                arguments['no_numbering'], arguments['save_source'], object['image_source'])
                    if not silent:
                        print(download_message)
                    if download_status != "success":
                        errorCount += 1
                        continue

                    if kind == 'fetched':
                        self.append_download_record(folder, object['image_link'])
                        if arguments['print_size'] and not silent:
                            print("Image Size: " + str(self.file_size(absolute_path)))
                    # download image_thumbnails
                    if arguments['thumbnail'] or arguments["thumbnail_only"]:
                        download_status, download_message_thumbnail = self.download_image_thumbnail(object['image_thumbnail_url'],main_directory,dir_name,return_image_name,arguments['print_urls'],arguments['socket_timeout'],arguments['print_size'],arguments['no_download'],arguments['save_source'],object['image_source'],arguments['ignore_urls'],arguments['user_agent'])
                        if not silent:
                            print(download_message_thumbnail)

                    number += 1
                    successes += 1
                    object['image_filename'] = return_image_name
                    items.append(object)  # Append all the links in the list named 'Links'
                    abs_path.append(absolute_path)
        finally:
            if pool:
                pool.shutdown()

        if successes < limit:
            print("\n\nUnfortunately all " + str(
                limit) + " could not be downloaded because some images were not downloadable. " + str(
                successes) + " is all we got for this search filter!")
        return items,errorCount,abs_path
