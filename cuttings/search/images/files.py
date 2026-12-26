"""Fetching and saving image files: retries, size limits, names, the download record."""

import io
import os
import re
import socket
import ssl
import tempfile
import time
from http.client import IncompleteRead, BadStatusLine
from urllib.parse import unquote
from urllib.request import Request, ProxyHandler, URLError, build_opener, urlopen, HTTPError

from cuttings.search.images import settings


class FilesMixin:
    """Fetching and saving image files: retries, size limits, names, the download record."""

    # make directories
    def create_directories(self,main_directory, dir_name,thumbnail,thumbnail_only):
        dir_name_thumbnail = dir_name + " - thumbnail"
        # make a search keyword  directory
        try:
            if not os.path.exists(main_directory):
                os.makedirs(main_directory)
                time.sleep(0.2)
                path = (dir_name)
                sub_directory = os.path.join(main_directory, path)
                if not os.path.exists(sub_directory):
                    os.makedirs(sub_directory)
                if thumbnail or thumbnail_only:
                    sub_directory_thumbnail = os.path.join(main_directory, dir_name_thumbnail)
                    if not os.path.exists(sub_directory_thumbnail):
                        os.makedirs(sub_directory_thumbnail)
            else:
                path = (dir_name)
                sub_directory = os.path.join(main_directory, path)
                if not os.path.exists(sub_directory):
                    os.makedirs(sub_directory)
                if thumbnail or thumbnail_only:
                    sub_directory_thumbnail = os.path.join(main_directory, dir_name_thumbnail)
                    if not os.path.exists(sub_directory_thumbnail):
                        os.makedirs(sub_directory_thumbnail)
        except OSError as e:
            if e.errno != 17:
                raise
            pass
        return

    # Some servers answer an image URL with an empty body or an HTML page (an error,
    # login or hotlink-protection page). Saving that as an image file gives a broken file.
    def not_an_image_reason(self, response, data):
        if not data:
            return "the server returned an empty response"
        headers = getattr(response, 'headers', None)
        content_type = (headers.get('Content-Type') or '') if headers is not None else ''
        if content_type.lower().startswith('text/'):
            return "the server returned a web page (" + content_type.split(';')[0] + "), not an image"
        return None

    # Open a URL, retrying rate limiting (429), temporary server errors (5xx), timeouts
    # and dropped connections with a growing wait (or the server's Retry-After).
    def open_url(self, url, user_agent=None, timeout=10, retries=3):
        req = Request(url, headers={"User-Agent": user_agent or settings.DEFAULT_USER_AGENT})
        proxy = getattr(self, 'proxy', None)
        handlers = []
        if proxy:
            proxy_url = proxy if '://' in proxy else 'http://' + proxy
            handlers.append(ProxyHandler({'http': proxy_url, 'https': proxy_url}))
        if self.url_guard is not None:
            problem = self.url_guard(url)
            if problem:
                raise URLError('%s refused: %s' % (url, problem))
            handlers.append(settings.GuardedRedirect(self.url_guard))
        opener = build_opener(*handlers) if handlers else None
        attempt = 0
        while True:
            try:
                if opener is not None:
                    return opener.open(req, None, timeout)
                return urlopen(req, None, timeout)
            except HTTPError as e:
                if e.code not in settings.RETRY_STATUS_CODES or attempt >= retries:
                    raise
                wait = self.retry_wait(e, attempt)
            except (URLError, socket.timeout, IOError) as e:
                reason = getattr(e, 'reason', e)
                temporary = isinstance(reason, socket.timeout) or 'timed out' in str(reason).lower() \
                    or 'reset by peer' in str(reason).lower()
                if not temporary or attempt >= retries:
                    raise
                wait = 2 ** attempt
            attempt += 1
            time.sleep(wait)

    # Seconds to wait before retrying: the server's Retry-After (capped at 60), else 1, 2, 4...
    def retry_wait(self, error, attempt):
        headers = getattr(error, 'headers', None)
        retry_after = headers.get('Retry-After') if headers is not None else None
        try:
            return min(max(float(retry_after), 0), 60)
        except (TypeError, ValueError):
            return 2 ** attempt

    # Download a URL into a temporary '.part' file in folder. The file only gets its real
    # name once it is complete, so a failed or interrupted download never leaves a broken
    # image behind. Returns (status, message, temp_path).
    def fetch_to_file(self, url, folder, user_agent=None, socket_timeout=None, max_size=None, what="image",
                      retries=3):
        timeout = float(socket_timeout) if socket_timeout else 10
        temp_path = None
        try:
            response = self.open_url(url, user_agent, timeout, retries)
            try:
                headers = getattr(response, 'headers', None)
                length = headers.get('Content-Length') if headers is not None else None
                if max_size and length and length.isdigit() and int(length) > max_size:
                    return 'fail', "Skipping %s: larger than --max_size (%s)" % (what, self.format_bytes(int(length))), None
                handle, temp_path = tempfile.mkstemp(suffix='.part', dir=folder or '.')
                first_chunk, total = b'', 0
                with os.fdopen(handle, 'wb') as output_file:
                    while True:
                        chunk = response.read(65536)
                        if not chunk:
                            break
                        if not total:
                            first_chunk = chunk
                        total += len(chunk)
                        if max_size and total > max_size:
                            raise ValueError("larger than --max_size")
                        output_file.write(chunk)
            finally:
                response.close()
            not_an_image = self.not_an_image_reason(response, first_chunk)
            if not_an_image:
                self.remove_file(temp_path)
                return 'fail', "Skipping %s: %s" % (what, not_an_image), None
            return 'success', '', temp_path
        except ValueError as e:
            message = "Skipping %s: %s" % (what, e)
        except HTTPError as e:
            message = "HTTPError on an image...trying next one... Error: " + str(e)
        except URLError as e:
            message = "URLError on an image...trying next one... Error: " + str(e)
        except ssl.CertificateError as e:
            message = "CertificateError on an image...trying next one... Error: " + str(e)
        except (IncompleteRead, BadStatusLine) as e:
            message = "IncompleteReadError on an image...trying next one... Error: " + str(e)
        except UnicodeEncodeError as e:
            message = "UnicodeEncodeError on an image...trying next one... Error: " + str(e)
        except (IOError, OSError, socket.timeout) as e:
            message = "IOError on an image...trying next one... Error: " + str(e)
        self.remove_file(temp_path)
        return 'fail', message, None

    def remove_file(self, path):
        if path:
            try:
                os.remove(path)
            except OSError:
                pass

    def format_bytes(self, size):
        for unit in ['bytes', 'KB', 'MB', 'GB']:
            if size < 1024.0:
                return "%3.1f %s" % (size, unit)
            size /= 1024.0
        return "%3.1f TB" % size

    # File name for an image: the last part of its URL without query string, URL-decoded
    # ('%28' -> '('), cleaned of characters filesystems reject, ending in the image format
    # and short enough for every filesystem (they allow 255 bytes per name).
    def clean_image_name(self, image_url, image_format):
        name = image_url.split('#')[0].split('?')[0]
        name = unquote(name[name.rfind('/') + 1:])
        name = self.sanitize_filename(name) or 'image'
        extension = "." + image_format
        position = name.lower().find(extension)
        if position < 0:
            name = name + extension
        else:
            name = name[:position + len(extension)]
        stem, extension = name[:-len(extension)], name[-len(extension):]
        while len((stem + extension).encode('utf-8')) > 150 and stem:
            stem = stem[:-1]
        return (stem or 'image') + extension

    # Checks that need no download. Returns a finished result tuple, or None to go ahead.
    def pre_download_check(self, image_url, image_format, format, ignore_urls, thumbnail_only, no_download):
        if ignore_urls:
            if any(url in image_url for url in ignore_urls.split(',')):
                return "fail", "Image ignored due to 'ignore url' parameter", None, image_url
        if thumbnail_only:
            return "success", "Skipping image download...", str(image_url[(image_url.rfind('/')) + 1:]), image_url
        if no_download:
            return "success","Printed url without downloading",None,image_url
        if format:
            # 'jpg' and 'jpeg' are the same format
            normalize = lambda f: 'jpg' if f == 'jpeg' else f
            if not image_format or normalize(image_format) != normalize(format):
                return 'fail', "Wrong image format returned. Skipping...", '', ''
        extensions = [".jpg", ".jpeg", ".gif", ".png", ".bmp", ".svg", ".webp", ".ico"]
        if not image_format or "." + image_format not in extensions:
            return 'fail', "Invalid or missing image format. Skipping...", '', ''
        return None

    # Give a completed download its final (numbered) name
    def store_image(self, temp_path, main_directory, dir_name, image_name, count, prefix, no_numbering, save_source, img_src):
        prefix = prefix + " " if prefix else ''
        file_name = prefix + image_name if no_numbering else prefix + str(count) + "." + image_name
        path = os.path.join(main_directory, dir_name, file_name)
        try:
            if hasattr(os, 'replace'):
                os.replace(temp_path, path)
            else:  # Python 2
                if os.path.exists(path):
                    os.remove(path)
                os.rename(temp_path, path)
            if save_source:
                with open(os.path.join(main_directory, save_source + ".txt"), 'a') as list_file:
                    list_file.write(path + '\t' + img_src + '\n')
        except (OSError, IOError) as e:
            self.remove_file(temp_path)
            return 'fail', "OSError on an image...trying next one... Error: " + str(e), '', ''
        return 'success', "Completed Image ====> " + file_name, file_name, os.path.abspath(path)

    # Number to give the next image so earlier downloads in the folder are not overwritten
    def next_free_number(self, folder, prefix=None):
        pattern = re.compile('^' + re.escape(prefix + ' ' if prefix else '') + r'(\d+)\.')
        highest = 0
        try:
            for name in os.listdir(folder):
                match = pattern.match(name)
                if match and not name.endswith('.part'):
                    highest = max(highest, int(match.group(1)))
        except OSError:
            pass
        return highest + 1

    # The record file lists the URLs already downloaded to a folder, one per line
    def load_download_record(self, folder, file_name=settings.DOWNLOAD_RECORD_FILE):
        try:
            with io.open(os.path.join(folder, file_name), 'r', encoding='utf-8') as f:
                return set(line.strip() for line in f if line.strip())
        except (IOError, OSError):
            return set()

    def append_download_record(self, folder, url, file_name=settings.DOWNLOAD_RECORD_FILE):
        try:
            with io.open(os.path.join(folder, file_name), 'a', encoding='utf-8') as f:
                f.write(url + '\n')
        except (IOError, OSError):
            pass
