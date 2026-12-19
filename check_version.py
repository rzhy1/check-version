import os
import requests
import re
import sys
from packaging import version
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

proxies = None  # 不使用代理

# ========== 读取 GITHUB_TOKEN 并配置请求头 ==========
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")
GITHUB_HEADERS = {
    "Accept": "application/vnd.github+json"
}
if GITHUB_TOKEN:
    # 按照你的 curl 写法设置 Authorization
    GITHUB_HEADERS["Authorization"] = f"token {GITHUB_TOKEN}"


def strip_tag_prefix(tag, prefix):
    """仅在标签确实以指定前缀开头时移除前缀。"""
    return tag[len(prefix):] if tag.startswith(prefix) else tag


def max_versioned_match(matches, program):
    """从正则匹配结果中安全选出最高版本；兼容字符串和 (version, suffix) 元组。"""
    if not matches:
        raise ValueError(f"{program}: 上游页面未匹配到任何版本，可能是页面结构变化或正则失效")
    def version_text(item):
        return item[0] if isinstance(item, tuple) else item
    return max(matches, key=lambda item: version.parse(version_text(item)))


def get_release_asset(data, program, preferred_suffixes=(".tar.gz", ".tar.xz", ".tar.bz2", ".tgz", ".zip")):
    """从 GitHub Release 中选择真实存在的源码资产，不盲取 assets[0]。"""
    assets = data.get("assets") or []
    for suffix in preferred_suffixes:
        for asset in assets:
            name = asset.get("name", "")
            url = asset.get("browser_download_url")
            if name.lower().endswith(suffix) and url:
                return url
    raise ValueError(f"{program}: GitHub Release 没有可用的源码附件（支持: {', '.join(preferred_suffixes)}）")

def measure_response_time(url, timeout=(5, 10), max_retries=1):
    """测量单个镜像的响应时间（秒），失败返回 None"""
    for attempt in range(max_retries + 1):
        try:
            start = time.perf_counter()
            resp = requests.get(url, proxies=proxies, timeout=timeout)
            resp.raise_for_status()
            elapsed = time.perf_counter() - start
            return elapsed
        except requests.exceptions.RequestException:
            if attempt == max_retries:
                return None
            time.sleep(0.5)

def select_fastest_mirror():
    primary = [
        "https://ftp.gnu.org/gnu",
        "https://ftpmirror.gnu.org/",
        "http://mirrors.kernel.org/gnu"
    ]
    other_mirrors = [
        "https://www.mirrorservice.org/sites/ftp.gnu.org/gnu",
        "https://ftp.halifax.rwth-aachen.de/gnu",
        "https://mirror.ibcp.fr/pub/gnu/",
        "https://mirror.cyberbits.eu/gnu/",
        "https://ftp.fau.de/gnu/",
        "https://ftp.halifax.rwth-aachen.de/gnu/",
        "https://ftp.nluug.nl/pub/gnu/",
        "https://mirrors.nju.edu.cn/gnu/",
        "https://mirrors.tuna.tsinghua.edu.cn/gnu/",
        "https://mirrors.ustc.edu.cn/gnu/"
    ]

    fastest_url = None
    fastest_time = float('inf')

    print("[测速] 正在测试 GNU 主要镜像...", file=sys.stderr)
    primary_results = []
    for mirror in primary:
        test_url = f"{mirror}/"
        elapsed = measure_response_time(test_url)
        if elapsed is not None:
            print(f"  {mirror:<35} {elapsed:.3f} 秒", file=sys.stderr)
            primary_results.append((mirror, elapsed))
        else:
            print(f"  {mirror:<35} 失败", file=sys.stderr)

    if primary_results:
        fastest_url, fastest_time = min(primary_results, key=lambda x: x[1])
        print(file=sys.stderr)
        print(f"[选择] 最快镜像: {fastest_url} ({fastest_time:.3f} 秒)\n", file=sys.stderr)
        return fastest_url

    print("[测速] 主要镜像均不可用，正在测试其他 GNU 镜像...", file=sys.stderr)
    for mirror in other_mirrors:
        test_url = f"{mirror}/"
        elapsed = measure_response_time(test_url)
        if elapsed is not None:
            print(f"  {mirror:<35} {elapsed:.3f} 秒", file=sys.stderr)
            if elapsed < fastest_time:
                fastest_time = elapsed
                fastest_url = mirror
        else:
            print(f"  {mirror:<35} 失败", file=sys.stderr)

    print(file=sys.stderr)

    if fastest_url is None:
        print("[警告] 所有候选镜像均不可用，使用原始镜像 https://mirrors.kernel.org/gnu\n", file=sys.stderr)
        return "https://mirrors.kernel.org/gnu"
    else:
        print(f"[选择] 最快镜像: {fastest_url} ({fastest_time:.3f} 秒)\n", file=sys.stderr)
        return fastest_url

#GNU_MIRROR = select_fastest_mirror()
GNU_MIRROR = "https://ftpmirror.gnu.org"

# ========== 版本与应用环境定义 ==========
current_versions = {
    "binutils": "2.47",
    "boost": "1.93.0",
    "c-ares": "1.34.9",
    "expat": "2.11.0",
    "gcc": "16.2.0",
    "gettext-tools": "1.0",
    "gmp": "6.3.0",
    "gnutls": "3.8.14",
    "gpg-error": "1.62",
    "gpgme": "2.3.1",
    "isl": "0.28",
    "libassuan": "3.0.2",
    "libiconv": "1.19.1",
    "libidn2": "2.3.8",
    "libmetalink": "0.1.3",
    "libmicrohttpd": "1.0.11",
    "libpsl": "0.23.3",
    "libressl": "4.4.1",
    "libssh2": "1.11.1",
    "libtasn1": "4.21.0",
    "libunistring": "1.5",
    "libxml2": "2.15.4",
    "libtorrent": "2.1.3",
    "mpc": "1.4.1",
    "mpfr": "4.2.2",
    "nettle": "4.0",
    "nghttp2": "1.71.0",
    "openssl": "4.1.1",
    "pcre2": "10.50",
    "sqlite": "3.55.0",
    "xz": "5.8.5",
    "zlib": "1.4",
    "zlib-ng": "2.3.3",
    "zstd": "1.6.0",
}

program_environments = {
    "binutils": "musl-cross、mingw_w64",
    "boost": "aria2-next",
    "c-ares": "wget、aria2c0、aria2c、aria2c1",
    "expat": "wget、aria2c0、aria2c、aria2-next",
    "gcc": "musl-cross、mingw_w64",
    "gettext-tools": "aria2c0",
    "gmp": "wget、wget2、aria2c、musl-cross",
    "gnutls": "wget、wget2",
    "gpg-error": "wget、wget2",
    "gpgme": "wget、wget2",
    "isl": "musl-cross",
    "libassuan": "wget、wget2",
    "libiconv": "wget、wget2",
    "libidn2": "wget、wget2",
    "libmetalink": "wget",
    "libmicrohttpd": "wget2",
    "libpsl": "wget、wget2",
    "libressl": "aria2c0",
    "libssh2": "aria2c0、aria2c、aria2c1",
    "libtasn1": "wget、wget2",
    "libunistring": "wget、wget2",
    "libxml2": "aria2c1",
    "libtorrent": "aria2-next",
    "mpc": "musl-cross",
    "mpfr": "musl-cross",
    "nettle": "wget、wget2",
    "nghttp2": "wget2、aria2-next",
    "openssl": "wget、aria2c0、aria2-next",
    "pcre2": "wget、wget2",
    "sqlite": "aria2c0、aria2c、aria2c1、aria2-next",
    "xz": "wget2、aria2c1",
    "zlib": "aria2c、aria2c0、aria2-next、musl-cross、john",
    "zlib-ng": "aria2c1",
    "zstd": "wget2、musl-cross",
}

# ========== 增强的 retry 函数（自动为 GitHub API 注入 Token 认证头）==========
def retry(func, url, max_retries=2, delay=1, proxies=None, program=None, timeout=(10, 20), headers=None):
    """请求失败时重试；max_retries 表示首次请求之外的重试次数。"""
    req_headers = headers
    if req_headers is None and "api.github.com" in url:
        req_headers = GITHUB_HEADERS

    for attempt in range(max_retries + 1):
        try:
            response = func(url, proxies=proxies, timeout=timeout, headers=req_headers)
            response.raise_for_status()
            return response
        except requests.exceptions.HTTPError as exc:
            response = exc.response
            if response is None:
                raise
            status = response.status_code
            is_rate_limited = status == 429 or (
                status == 403 and (
                    response.headers.get("X-RateLimit-Remaining") == "0"
                    or "rate limit" in response.text.lower()
                )
            )
            retryable = status >= 500 or is_rate_limited
            if not retryable or attempt >= max_retries:
                raise
            retry_after = response.headers.get("Retry-After")
            reset_at = response.headers.get("X-RateLimit-Reset") if is_rate_limited else None
            wait = delay * (2 ** attempt)
            if retry_after:
                try:
                    wait = max(wait, float(retry_after))
                except ValueError:
                    pass
            elif reset_at:
                try:
                    wait = max(wait, float(reset_at) - time.time() + 1)
                except ValueError:
                    pass
            time.sleep(min(max(wait, 0), 60))
        except requests.exceptions.RequestException:
            if attempt >= max_retries:
                raise
            time.sleep(min(delay * (2 ** attempt), 30))

    raise RuntimeError(f"{program or url}: 请求重试耗尽")

# ========== 显式带 Token 的 GitHub API GET 请求 ==========
# 等价于 shell 中的:
#   retry curl -s -H "Authorization: token $GITHUB_TOKEN" <url>
def github_api_get(url, proxies=None, timeout=(10, 20), max_retries=2, delay=1):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "version-checker",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"token {GITHUB_TOKEN}"
    return retry(
        requests.get, url,
        max_retries=max_retries, delay=delay,
        proxies=proxies, timeout=timeout, headers=headers,
    )

# ========== 版本获取函数 ==========
def get_latest_version(program, proxies=None):
    if program == "boost":
        url = "https://www.boost.org/users/download/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r"boost[_-](\d+)[._](\d+)[._](\d+)", response.text, re.IGNORECASE)
        if not matches:
            raise ValueError("Boost: 下载页面未匹配到版本号")
        latest_parts = max(matches, key=lambda x: version.parse(".".join(x)))
        latest_version = ".".join(latest_parts)
        boost_tag = "_".join(latest_parts)
        download_url = f"https://archives.boost.io/release/{latest_version}/source/boost_{boost_tag}.tar.gz"
        return latest_version, download_url

    elif program == "libtorrent":
        url = "https://api.github.com/repos/arvidn/libtorrent/releases/latest"
        response = github_api_get(url, proxies=proxies)
        data = response.json()
        tag_name = data.get("tag_name")
        if not tag_name:
            raise ValueError("libtorrent: GitHub Release 缺少 tag_name")
        latest_version = strip_tag_prefix(tag_name, "v")
        download_url = get_release_asset(data, program, (".tar.gz", ".tar.xz", ".zip"))
        return latest_version, download_url

        if program == "zlib":
        url = "https://api.github.com/repos/madler/zlib/releases/latest"
        response = github_api_get(url, proxies=proxies)
        data = response.json()
        latest_version = strip_tag_prefix(data["tag_name"], "v")
        download_url = get_release_asset(data, program)
        return latest_version, download_url

    elif program == "zstd":
        url = "https://api.github.com/repos/facebook/zstd/releases/latest"
        response = github_api_get(url, proxies=proxies)
        data = response.json()
        latest_version = strip_tag_prefix(data["tag_name"], "v")
        download_url = get_release_asset(data, program)
        return latest_version, download_url

    elif program == "gmp":
        url = f"{GNU_MIRROR}/gmp/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="gmp-([0-9.]+)\.tar\.(xz|gz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, archive_ext = latest_entry
        download_url = f"{GNU_MIRROR}/gmp/gmp-{latest_version}.tar.{archive_ext}"
        return latest_version, download_url

    elif program == "isl":
        url = "https://libisl.sourceforge.io/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="isl-([\d.]+)\.tar\.xz"', response.text)
        latest_version = max_versioned_match(matches, program)
        download_url = f"https://libisl.sourceforge.io/isl-{latest_version}.tar.xz"
        return latest_version, download_url

    elif program == "mpfr":
        url = f"{GNU_MIRROR}/mpfr/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="mpfr-([0-9.]+)\.tar\.(xz|gz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, archive_ext = latest_entry
        download_url = f"{GNU_MIRROR}/mpfr/mpfr-{latest_version}.tar.{archive_ext}"
        return latest_version, download_url

    elif program == "mpc":
        url = f"{GNU_MIRROR}/mpc/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="mpc-([0-9.]+)\.tar\.(gz|xz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, ext = latest_entry
        download_url = f"{GNU_MIRROR}/mpc/mpc-{latest_version}.tar.{ext}"
        return latest_version, download_url

    elif program == "binutils":
        url = f"{GNU_MIRROR}/binutils/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="binutils-([0-9.]+)\.tar\.(xz|gz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, archive_ext = latest_entry
        download_url = f"{GNU_MIRROR}/binutils/binutils-{latest_version}.tar.{archive_ext}"
        return latest_version, download_url

    elif program == "gcc":
        url = f"{GNU_MIRROR}/gcc/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="gcc-([0-9.]+)/"', response.text)
        version_matches = [m for m in matches if re.match(r"^\d+(\.\d+)+$", m)]
        if not version_matches:
            raise ValueError("gcc: GNU 镜像目录中未找到有效版本目录")
        latest_version = max(version_matches, key=version.parse)
        download_url = f"{GNU_MIRROR}/gcc/gcc-{latest_version}/gcc-{latest_version}.tar.xz"
        return latest_version, download_url

    elif program == "nettle":
        url = f"{GNU_MIRROR}/nettle/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="nettle-([0-9.]+)\.tar\.(gz|xz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, archive_ext = latest_entry
        download_url = f"{GNU_MIRROR}/nettle/nettle-{latest_version}.tar.{archive_ext}"
        return latest_version, download_url

    elif program == "libtasn1":
        url = f"{GNU_MIRROR}/libtasn1/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="libtasn1-([0-9.]+)\.tar\.(gz|xz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, archive_ext = latest_entry
        download_url = f"{GNU_MIRROR}/libtasn1/libtasn1-{latest_version}.tar.{archive_ext}"
        return latest_version, download_url

    elif program == "libunistring":
        url = f"{GNU_MIRROR}/libunistring/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="libunistring-([0-9.]+)\.tar\.(gz|xz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, archive_ext = latest_entry
        download_url = f"{GNU_MIRROR}/libunistring/libunistring-{latest_version}.tar.{archive_ext}"
        return latest_version, download_url

    elif program == "gpg-error":
        url = "https://www.gnupg.org/ftp/gcrypt/libgpg-error/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="libgpg-error-([0-9.]+)\.tar\.(gz|xz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, archive_ext = latest_entry
        download_url = f"https://www.gnupg.org/ftp/gcrypt/libgpg-error/libgpg-error-{latest_version}.tar.{archive_ext}"
        return latest_version, download_url

    elif program == "libassuan":
        url = "https://www.gnupg.org/ftp/gcrypt/libassuan/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="libassuan-([0-9.]+)\.tar\.(bz2|xz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, archive_ext = latest_entry
        download_url = f"https://www.gnupg.org/ftp/gcrypt/libassuan/libassuan-{latest_version}.tar.{archive_ext}"
        return latest_version, download_url

    elif program == "gpgme":
        url = "https://www.gnupg.org/ftp/gcrypt/gpgme/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="gpgme-([0-9.]+)\.tar\.(bz2|xz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, archive_ext = latest_entry
        download_url = f"https://www.gnupg.org/ftp/gcrypt/gpgme/gpgme-{latest_version}.tar.{archive_ext}"
        return latest_version, download_url

    elif program == "c-ares":
        url = "https://api.github.com/repos/c-ares/c-ares/releases/latest"
        response = github_api_get(url, proxies=proxies)
        data = response.json()
        latest_version = strip_tag_prefix(data["tag_name"], "v")
        download_url = get_release_asset(data, program, (".tar.gz", ".tar.xz", ".tar.bz2", ".tgz"))
        return latest_version, download_url

    elif program == "gettext-tools":
        url = "https://api.github.com/repos/vslavik/gettext-tools-windows/releases/latest"
        response = github_api_get(url, proxies=proxies)
        data = response.json()
        latest_version = strip_tag_prefix(data["tag_name"], "v")
        download_url = get_release_asset(data, program, (".zip",))
        return latest_version, download_url

    elif program == "libiconv":
        url = f"{GNU_MIRROR}/libiconv/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="libiconv-([0-9.]+)\.tar\.(gz|xz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, archive_ext = latest_entry
        download_url = f"{GNU_MIRROR}/libiconv/libiconv-{latest_version}.tar.{archive_ext}"
        return latest_version, download_url

    elif program == "libidn2":
        url = f"{GNU_MIRROR}/libidn/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="libidn2-([0-9.]+)\.tar\.(gz|xz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, archive_ext = latest_entry
        download_url = f"{GNU_MIRROR}/libidn/libidn2-{latest_version}.tar.{archive_ext}"
        return latest_version, download_url

    elif program == "libpsl":
        url = "https://api.github.com/repos/rockdaboot/libpsl/releases/latest"
        response = github_api_get(url, proxies=proxies)
        data = response.json()
        latest_version = strip_tag_prefix(data["tag_name"], "v")
        download_url = get_release_asset(data, program)
        return latest_version, download_url

    elif program == "libressl":
        base_url = "https://ftp.openbsd.org/pub/OpenBSD/LibreSSL/"
        response = retry(requests.get, base_url, proxies=proxies, program=program)
        matches = re.findall(r'href="libressl-([0-9.]+)\.tar\.gz"', response.text)
        latest_version = max_versioned_match(matches, program)
        download_url = f"{base_url}libressl-{latest_version}.tar.gz"
        return latest_version, download_url

    elif program == "pcre2":
        url = "https://api.github.com/repos/PCRE2Project/pcre2/releases/latest"
        response = github_api_get(url, proxies=proxies)
        data = response.json()
        latest_version = data["tag_name"].replace('pcre2-', '')
        download_url = get_release_asset(data, program)
        return latest_version, download_url

    elif program == "expat":
        url = "https://api.github.com/repos/libexpat/libexpat/releases/latest"
        response = github_api_get(url, proxies=proxies)
        data = response.json()
        latest_version = strip_tag_prefix(data["tag_name"], "R_").replace('_', '.')
        download_url = get_release_asset(data, program)
        return latest_version, download_url

    elif program == "openssl":
        url = "https://api.github.com/repos/openssl/openssl/releases/latest"
        response = github_api_get(url, proxies=proxies)
        data = response.json()
        tag_name = data["tag_name"]
        latest_version = strip_tag_prefix(tag_name, "openssl-")
        download_url = get_release_asset(data, program, (".tar.gz",))
        return latest_version, download_url

    elif program == "libmetalink":
        url = "https://api.github.com/repos/metalink-dev/libmetalink/releases/latest"
        response = github_api_get(url, proxies=proxies)
        data = response.json()
        latest_version = strip_tag_prefix(data["tag_name"], "release-")
        download_url = get_release_asset(data, program)
        return latest_version, download_url

    elif program == "gnutls":
        base_url = "https://www.gnupg.org/ftp/gcrypt/gnutls/"
        response = retry(requests.get, base_url, proxies=proxies, program=program)
        version_dir_matches = re.findall(r'href="v([\d.]+)"', response.text)
        if not version_dir_matches:
            raise ValueError("gnutls: 上游目录未找到版本目录")
        latest_version_dir = max(version_dir_matches, key=version.parse)
        version_url = base_url + f"v{latest_version_dir}/"
        version_response = retry(requests.get, version_url, proxies=proxies, program=program)
        matches = re.findall(r'href="gnutls-([\d.]+)\.tar\.xz"', version_response.text)
        latest_version = max_versioned_match(matches, program)
        download_url = f"https://www.gnupg.org/ftp/gcrypt/gnutls/v{latest_version_dir}/gnutls-{latest_version}.tar.xz"
        return latest_version, download_url

    elif program == "nghttp2":
        url = "https://api.github.com/repos/nghttp2/nghttp2/releases/latest"
        response = github_api_get(url, proxies=proxies)
        data = response.json()
        latest_version = strip_tag_prefix(data["tag_name"], "v")
        download_url = get_release_asset(data, program, (".tar.gz", ".tar.xz", ".tar.bz2", ".tgz"))
        return latest_version, download_url

    elif program == "libmicrohttpd":
        url = f"{GNU_MIRROR}/libmicrohttpd/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="libmicrohttpd-([0-9.]+)\.tar\.(gz|xz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, archive_ext = latest_entry
        download_url = f"{GNU_MIRROR}/libmicrohttpd/libmicrohttpd-{latest_version}.tar.{archive_ext}"
        return latest_version, download_url

    elif program == "zlib-ng":
        url = "https://api.github.com/repos/zlib-ng/zlib-ng/releases/latest"
        response = github_api_get(url, proxies=proxies)
        data = response.json()
        latest_version = strip_tag_prefix(data["tag_name"], "v")
        download_url = get_release_asset(data, program)
        return latest_version, download_url

    elif program == "libssh2":
        url = "https://libssh2.org/download/"
        response = retry(requests.get, url, proxies=proxies, program=program)
        matches = re.findall(r'href="libssh2-([0-9.]+)\.tar\.(xz|gz)"', response.text)
        latest_entry = max_versioned_match(matches, program)
        latest_version, archive_ext = latest_entry
        download_url = f"https://libssh2.org/download/libssh2-{latest_version}.tar.{archive_ext}"
        return latest_version, download_url

    elif program == "libxml2":
        base_url = "https://download.gnome.org/sources/libxml2/"
        response = retry(requests.get, base_url, program=program, proxies=proxies)
        html = response.text
        main_versions = re.findall(r'href="(\d+\.\d+/)"', html)
        main_versions = [v.strip('/') for v in main_versions]
        if not main_versions:
            raise ValueError("libxml2: GNOME 源目录未找到版本目录")
        main_versions.sort(key=lambda v: version.parse(v), reverse=True)
        latest_main = main_versions[0]
        response = retry(requests.get, f"{base_url}{latest_main}/", program=program, proxies=proxies)
        html = response.text
        files = re.findall(r'href="(libxml2-(\d+\.\d+\.\d+)\.tar\.xz)"', html)
        if not files:
            raise ValueError(f"libxml2: {latest_main} 目录中未找到 .tar.xz 源码包")
        latest_file = max(files, key=lambda x: version.parse(x[1]))
        download_url = f"{base_url}{latest_main}/{latest_file[0]}"
        latest_version = latest_file[1]
        return latest_version, download_url

    elif program == "xz":
        url = "https://api.github.com/repos/tukaani-project/xz/releases/latest"
        response = github_api_get(url, proxies=proxies)
        data = response.json()
        tag_name = data.get("tag_name")
        if not tag_name:
            raise ValueError("XZ: GitHub Release 缺少 tag_name")
        latest_version = strip_tag_prefix(tag_name, "v")
        download_url = get_release_asset(data, program, (".tar.gz", ".tar.xz", ".tar.bz2"))
        return latest_version, download_url

    elif program == "sqlite":
        index_url = "https://www.sqlite.org/index.html"
        response = retry(requests.get, index_url, proxies=proxies)
        html = response.text
        version_match = re.search(r'>Version ([0-9.]+)<', html)
        if not version_match:
            return None, None
        latest_version = version_match.group(1)
        download_url = "https://www.sqlite.org/download.html"
        response = retry(requests.get, download_url, proxies=proxies)
        html = response.text
        csv_block = re.search(
            r'Download product data for scripts to read(.*?)-->',
            html,
            re.DOTALL
        )
        if csv_block:
            csv_data = csv_block.group(1)
            tarball_match = re.search(
                r'PRODUCT,[^,]*,\s*([^,]+sqlite-autoconf[^,]+\.tar\.gz)',
                csv_data
            )
            if tarball_match:
                relative_path = tarball_match.group(1).strip()
                download_url = f"https://www.sqlite.org/{relative_path}"
                return latest_version, download_url
        return None, None

    else:
        raise ValueError(f"不支持的程序: {program}")

def fetch_program(program):
    current_version = current_versions[program]
    try:
        latest_version, download_url = get_latest_version(program, proxies=proxies)
        if latest_version is None or download_url is None:
            return program, current_version, None, None, "⚠️ 获取版本信息失败"
        if version.parse(latest_version) > version.parse(current_version):
            return program, current_version, latest_version, download_url, "🔴🔴 需更新"
        else:
            return program, current_version, latest_version, download_url, "已是最新版"
    except Exception as e:
        error_detail = f"{type(e).__name__}: {e}"
        print(f"[错误] {program}: {error_detail}", file=sys.stderr)
        return program, current_version, None, None, f"❌ 获取失败（{type(e).__name__}）"

# ==========================
# 主调度 - 并发执行
# ==========================
def main():
    results = []
    
    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(fetch_program, prog): prog for prog in current_versions.keys()}
        for future in as_completed(futures):
            results.append(future.result())
    
    # 按程序名字母顺序排序
    results.sort(key=lambda x: x[0])
    
    update_found = False
    table = "| 程序 | 当前版本 | 最新版本 | 状态 | 下载地址 | 备注 |\n| --- | --- | --- | --- | --- | --- |\n"
    
    for program, cur_ver, latest_ver, url, status in results:
        if status.startswith("🔴"):
            update_found = True
        if latest_ver and url:
            table += f"| {program} | {cur_ver} | {latest_ver} | {status} | [下载链接]({url}) | {program_environments.get(program, '通用')} |\n"
        else:
            table += f"| {program} | {cur_ver} | N/A | {status} | N/A | {program_environments.get(program, '通用')} |\n"
    
    print(table)
    if not update_found:
        if any(status.startswith(("❌", "⚠️")) for _, _, _, _, status in results):
            print("- 检测结束，但存在获取失败项；不能据此认定所有程序均为最新版")
        else:
            print("- 检测结束，所有程序都没有更新的版本")


if __name__ == "__main__":
    main()
