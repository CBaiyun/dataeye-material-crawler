"""
DataEye ADXray 买量榜单视频素材自动下载器
------------------------------------------------
通过 CDP 连接本机已登录的 Chrome 会话，抓取 5 个买量榜单，
对每榜前 N 个产品下载其爆款视频素材前 M 条（去重），
按 日期/榜单/产品 建文件夹保存，并生成日志 + 汇总清单(CSV)。

运行前提：
  1. 已用 --remote-debugging-port=9222 启动并登录 DataEye 的 Chrome
     （见 launch_chrome.ps1）。
  2. pip install playwright requests ; python -m playwright install chromium

用法：
  python dataeye_crawler.py            # 默认小范围测试 (见 CONFIG)
"""
import csv
import hashlib
import json
import re
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

# 控制台可能是 GBK，强制 UTF-8 输出并对无法编码的字符做替换，避免 print 崩溃
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# ----------------------------- 配置 -----------------------------
CDP_URL = "http://127.0.0.1:9222"
BASE = "https://adxray.dataeye.com"
HOME_URL = BASE + "/index/home#/Product"
OUTPUT_ROOT = Path(r"D:\Cursor\dataeye_素材")
SECRET = "g:%w0k7&q1v9^tRnLz!M"

# 抓取范围（小范围测试；正式运行改为 10 / 10）
TOP_PRODUCTS = 10          # 每个榜单取前 N 个产品
MATERIALS_PER_PRODUCT = 5  # 每个产品下载爆款素材前 M 条
RANKING_DAYS = 7           # 榜单统计窗口（天）
MATERIAL_START = "2015-01-01"  # 素材统计起始（覆盖全周期热门素材）
MATERIAL_PAGE_SIZE = 48    # 素材每页条数（与站点一致）
MATERIAL_MAX_PAGES = 6     # 最多翻几页以凑够可下载视频

# 榜单定义：endpoint + 关键参数
# 当前仅抓取「游戏买量总榜」前10产品 × 每个5条 = 50。
# 若需恢复全部5榜，取消下方注释项即可。
RANKINGS = [
    {"name": "游戏买量总榜", "endpoint": "/product/listHotProductRanking",
     "tabType": "totalRanking", "addictionType": 0},
    # {"name": "中重度游戏买量榜", "endpoint": "/product/listHotProductRanking",
    #  "tabType": "totalRanking", "addictionType": 1},
    # {"name": "轻度游戏买量榜", "endpoint": "/product/listHotProductRanking",
    #  "tabType": "totalRanking", "addictionType": 2},
    # {"name": "游戏买量新品榜", "endpoint": "/product/listNewProductRanking",
    #  "tabType": "newRanking", "addictionType": 0},
    # {"name": "游戏买量预约榜", "endpoint": "/product/listReleaseProductRanking",
    #  "tabType": "orderRanking", "addictionType": 0},
]

# ----------------------------- 工具 -----------------------------

def now_ts():
    return int(time.time() * 10)  # parseInt(Date.now()/100)


def compute_sign(params: dict) -> str:
    items = []
    for k in sorted(params.keys()):
        v = params[k]
        if isinstance(v, str):
            v = v.strip()
        items.append(f"{k}={'' if v is None else v}")
    s = "&".join(items) + "&key=" + SECRET
    return hashlib.md5(s.encode("utf-8")).hexdigest().upper()


def build_body(params: dict, token: str) -> str:
    sign = compute_sign(params)
    full = dict(params)
    full["sign"] = sign
    full["token"] = token or ""
    return "&".join(f"{k}={'' if full[k] is None else full[k]}" for k in full)


def safe_name(s: str, maxlen: int = 80) -> str:
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(s)).strip().strip(".")
    return (s or "unknown")[:maxlen]


JS_FETCH = """
async ([path, body]) => {
  const r = await fetch(path, {method:'POST',
    headers:{'Content-Type':'application/x-www-form-urlencoded'},
    body: body, credentials:'include'});
  return {status: r.status, text: await r.text()};
}
"""


class Logger:
    def __init__(self, path: Path):
        self.path = path
        self.fh = open(path, "a", encoding="utf-8")

    def log(self, msg, level="INFO"):
        line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} [{level}] {msg}"
        try:
            print(line)
        except Exception:
            try:
                sys.stdout.buffer.write((line + "\n").encode("utf-8", "replace"))
            except Exception:
                pass
        self.fh.write(line + "\n")
        self.fh.flush()

    def close(self):
        self.fh.close()


# --------------------------- 核心逻辑 ---------------------------

class Crawler:
    def __init__(self):
        self.run_date = datetime.now().strftime("%Y-%m-%d")
        self.date_root = OUTPUT_ROOT / self.run_date
        self.date_root.mkdir(parents=True, exist_ok=True)
        self.logger = Logger(self.date_root / "run.log")
        self.summary_rows = []          # 汇总清单
        self.downloaded_hashes = set()   # 全局素材去重 (按素材标识)
        self.token = ""
        self.page = None
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
            "Referer": BASE + "/",
        })

    def api(self, path: str, params: dict) -> dict:
        """通过浏览器内 fetch 调用接口（带登录 cookie + 签名）。"""
        body = build_body(params, self.token)
        res = self.page.evaluate(JS_FETCH, [path, body])
        if res["status"] != 200:
            raise RuntimeError(f"HTTP {res['status']} for {path}")
        data = json.loads(res["text"])
        if data.get("statusCode") == 401 or data.get("msg") == "Unauthorized":
            raise PermissionError("登录失效/未授权 (401)")
        if data.get("statusCode") != 200:
            raise RuntimeError(f"接口返回异常 {data.get('statusCode')}: {data.get('msg')}")
        return data

    # ---- 榜单 ----
    def fetch_ranking(self, rk: dict):
        end = datetime.now()
        start = end - timedelta(days=RANKING_DAYS - 1)
        params = {
            "searchType": 1, "pageId": 1, "pageSize": max(TOP_PRODUCTS, 10), "top": 500,
            "mobileType": "", "startDate": start.strftime("%Y-%m-%d"),
            "endDate": end.strftime("%Y-%m-%d"), "type": "", "themes": "",
            "playRules": "", "artStyles": "", "chargesType": "", "adForm": "INFO_FLOW",
            "addictionType": rk["addictionType"], "tabType": rk["tabType"], "thisTimes": now_ts(),
        }
        data = self.api(rk["endpoint"], params)
        return data.get("content", []) or []

    # ---- 素材 ----
    def fetch_materials_page(self, product_id, first_seen, page_id):
        start_date = first_seen if first_seen else MATERIAL_START
        params = {
            "pageId": page_id, "pageSize": MATERIAL_PAGE_SIZE, "sortBy": "",
            "startDate": start_date, "endDate": datetime.now().strftime("%Y-%m-%d"),
            "isSimilar": 0, "productId": product_id, "thisTimes": now_ts(),
        }
        data = self.api("/material/searchMaterial", params)
        content = data.get("content") or {}
        search_list = content.get("searchList") if isinstance(content, dict) else (content or [])
        page = data.get("page") or {}
        total_page = page.get("totalPage", 1)
        return search_list or [], total_page

    def collect_downloadable_videos(self, product_id, first_seen, need):
        """翻页累积可下载(.mp4)的视频素材，按默认热度顺序，去重，返回前 need 条候选(多取些备用)。"""
        seen_ids = set()
        out = []
        for pid in range(1, MATERIAL_MAX_PAGES + 1):
            items, total_page = self.fetch_materials_page(product_id, first_seen, pid)
            if not items:
                break
            for m in items:
                if m.get("materialType") != 2:
                    continue
                url = self.extract_video_url(m)
                if not url:
                    continue
                ident = self.material_identity(m)
                if ident in seen_ids:
                    continue
                seen_ids.add(ident)
                out.append((m, url, ident))
            if len(out) >= need or pid >= total_page:
                break
        return out

    @staticmethod
    def extract_video_url(item: dict):
        """仅返回可直接下载的 .mp4 直链（无后缀的 OSS 地址不可下载）。"""
        vl = item.get("videoList")
        if isinstance(vl, list) and vl:
            for v in vl:
                if v and ".mp4" in v:
                    return v
        return None

    @staticmethod
    def material_title(item: dict):
        cr = item.get("creative") or {}
        for key in ("title1", "title", "title2"):
            if cr.get(key):
                return cr[key]
        return item.get("title") or ""

    @staticmethod
    def material_identity(item: dict):
        return str(item.get("id") or item.get("materialId") or
                   json.dumps(item, sort_keys=True)[:120])

    @staticmethod
    def material_metrics(item: dict) -> dict:
        """提取投放数据。"""
        fs = item.get("materialFirstSeen") or ""
        ls = item.get("materialLastSeen") or ""
        cycle = f"{fs} ~ {ls}" if (fs or ls) else ""
        newplan = (f"今日{item.get('newCreativenum0', 0)}/"
                   f"昨日{item.get('newCreativenum1', 0)}/"
                   f"近3天{item.get('newCreativenum3', 0)}/"
                   f"近7天{item.get('newCreativenum7', 0)}")
        return {
            "累计投放(天)": item.get("materialDays", ""),
            "关联计划": item.get("creativeNum", ""),
            "新增计划": newplan,
            "预估转化量": item.get("downloadNum", ""),
            "预估曝光量": item.get("exposureNum", ""),
            "投放周期": cycle,
            "时长(秒)": round((item.get("durationMillis") or 0) / 1000, 1),
            "点赞数": item.get("likeNum", ""),
            "播放数": item.get("playNum", ""),
            "评论数": item.get("commentNum", ""),
            "转发数": item.get("forwardNum", ""),
            "投放媒体": "、".join(m.get("mediaName", "") for m in (item.get("medias") or [])),
        }

    def download_video(self, url: str, dest: Path) -> bool:
        try:
            with self.session.get(url, stream=True, timeout=60) as r:
                r.raise_for_status()
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_suffix(dest.suffix + ".part")
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(8192):
                        if chunk:
                            f.write(chunk)
                tmp.rename(dest)
            return dest.stat().st_size > 0
        except Exception as e:
            self.logger.log(f"下载失败 {url} -> {e}", "ERROR")
            return False

    # ---- 主流程 ----
    def connect(self):
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.connect_over_cdp(CDP_URL)
        ctx = self.browser.contexts[0]
        self.page = None
        for pg in ctx.pages:
            if "adxray.dataeye.com" in pg.url:
                self.page = pg
                break
        if self.page is None:
            self.page = ctx.new_page()
            self.page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)
            self.page.wait_for_timeout(4000)
        self.token = self.page.evaluate("() => (window.App && window.App.userKey) || ''")
        # 同步 cookie 给 requests（CDN 下载一般无需 cookie，但带上更稳妥）
        for c in ctx.cookies():
            try:
                self.session.cookies.set(c["name"], c["value"], domain=c.get("domain", "").lstrip("."))
            except Exception:
                pass
        self.logger.log(f"已连接 Chrome，token长度={len(self.token)}")

    def run(self):
        self.connect()
        for rk in RANKINGS:
            rname = rk["name"]
            self.logger.log(f"===== 榜单：{rname} =====")
            try:
                products = self.fetch_ranking(rk)
            except PermissionError as e:
                self.logger.log(f"榜单[{rname}] 登录失效，跳过：{e}", "ERROR")
                self.summary_rows.append(self._row(rname, "", "", "", "", "", False, "登录失效"))
                continue
            except Exception as e:
                self.logger.log(f"榜单[{rname}] 获取失败，跳过：{e}", "ERROR")
                self.summary_rows.append(self._row(rname, "", "", "", "", "", False, f"榜单获取失败:{e}"))
                continue

            if not products:
                self.logger.log(f"榜单[{rname}] 无数据，跳过", "WARN")
                self.summary_rows.append(self._row(rname, "", "", "", "", "", False, "榜单无数据"))
                continue

            top = products[:TOP_PRODUCTS]
            if len(top) < TOP_PRODUCTS:
                self.logger.log(f"榜单[{rname}] 产品不足({len(top)}<{TOP_PRODUCTS})，按实际处理", "WARN")

            for idx, prod in enumerate(top, 1):
                pid = prod.get("productId")
                pname = prod.get("productName") or f"product_{pid}"
                rank = prod.get("ranking", idx)
                first_seen = prod.get("firstSeen") or prod.get("releaseDate")
                self.logger.log(f"[{rname}] #{rank} {pname} (id={pid})")
                prod_dir = self.date_root / safe_name(rname) / f"{rank:02d}_{safe_name(pname)}"
                try:
                    # 多取一些候选，以应对下载失败/重复
                    candidates = self.collect_downloadable_videos(
                        pid, first_seen, MATERIALS_PER_PRODUCT * 2)
                except PermissionError:
                    self.logger.log(f"  素材登录失效，跳过", "ERROR")
                    self.summary_rows.append(self._row(rname, rank, pname, "", "", "", False, "登录失效"))
                    continue
                except Exception as e:
                    self.logger.log(f"  素材获取失败：{e}", "ERROR")
                    self.summary_rows.append(self._row(rname, rank, pname, "", "", "", False, f"素材获取失败:{e}"))
                    continue

                if not candidates:
                    self.logger.log("  无可下载视频素材", "WARN")
                    self.summary_rows.append(self._row(rname, rank, pname, "", "", "", False, "无可下载视频素材"))
                    continue

                got = 0
                for m, url, ident in candidates:
                    if got >= MATERIALS_PER_PRODUCT:
                        break
                    title = self.material_title(m) or ident
                    metrics = self.material_metrics(m)
                    if ident in self.downloaded_hashes:
                        self.logger.log(f"  跳过(重复) id={ident}")
                        continue
                    base = safe_name(f"{got+1:02d}_{ident}_{title}")
                    dest = prod_dir / (base + ".mp4")
                    ok = self.download_video(url, dest)
                    if ok:
                        self.downloaded_hashes.add(ident)
                        got += 1
                        self.logger.log(f"  OK {dest.name}")
                        # 保存视频元数据 sidecar JSON
                        self._save_meta(prod_dir / (base + ".json"), rname, rank, pname, title, url, m, metrics)
                        self.summary_rows.append(self._row(rname, rank, pname, title, url, str(dest), True, "", metrics))
                    else:
                        self.summary_rows.append(self._row(rname, rank, pname, title, url, str(dest), False, "下载失败", metrics))
                if got < MATERIALS_PER_PRODUCT:
                    self.logger.log(f"  素材不足：仅获取 {got}/{MATERIALS_PER_PRODUCT} 条", "WARN")
                self.logger.log(f"  完成：成功 {got} 条")

        self.write_summary()
        self.logger.log("全部完成。")
        self.browser.close()
        self.pw.stop()
        self.logger.close()

    METRIC_COLS = ["累计投放(天)", "关联计划", "新增计划", "预估转化量", "预估曝光量",
                   "投放周期", "时长(秒)", "点赞数", "播放数", "评论数", "转发数", "投放媒体"]

    def _row(self, ranking_name, rank, product, title, url, path, ok, reason, metrics=None):
        row = {
            "运行日期": self.run_date, "榜单名": ranking_name, "排名": rank,
            "产品名": product, "素材标题/标识": title, "素材链接": url,
            "本地文件路径": path, "是否下载成功": "是" if ok else "否", "失败原因": reason,
        }
        for c in self.METRIC_COLS:
            row[c] = (metrics or {}).get(c, "")
        return row

    def _save_meta(self, path, rname, rank, pname, title, url, item, metrics):
        meta = {
            "运行日期": self.run_date, "榜单名": rname, "排名": rank, "产品名": pname,
            "素材ID": item.get("id"), "素材标题": title, "素材链接": url,
            **metrics,
            "原始字段": {k: item.get(k) for k in (
                "id", "materialDays", "creativeNum", "materialNum", "productNum",
                "downloadNum", "exposureNum", "playNum", "likeNum", "commentNum",
                "forwardNum", "newCreativenum0", "newCreativenum1", "newCreativenum3",
                "newCreativenum7", "materialFirstSeen", "materialLastSeen",
                "durationMillis", "materialWidth", "materialHigh")},
        }
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            self.logger.log(f"  元数据保存失败：{e}", "WARN")

    def write_summary(self):
        cols = ["运行日期", "榜单名", "排名", "产品名", "素材标题/标识", "素材链接",
                "本地文件路径", "是否下载成功", "失败原因"] + self.METRIC_COLS
        out = self.date_root / f"汇总清单_{self.run_date}.csv"
        with open(out, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(self.summary_rows)
        self.logger.log(f"汇总清单已保存：{out}（共 {len(self.summary_rows)} 行）")


if __name__ == "__main__":
    c = Crawler()
    try:
        c.run()
    except Exception:
        c.logger.log("致命错误:\n" + traceback.format_exc(), "FATAL")
        c.write_summary()
        raise
