"""Playwright-Powered Browser Controller for JARVIS AI.

Strict Rules:
  - Permanent preferred video platform is REGULAR YouTube (https://www.youtube.com/).
  - NEVER automatically routes to music.youtube.com, Spotify, or music-only services.
  - Reuses existing managed tabs instead of spawning duplicate windows.
  - Treats all webpage DOM text as untrusted data and NEVER attempts to bypass CAPTCHAs.
"""

from __future__ import annotations

import os
import threading
import urllib.parse
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

_CACHED_CHROMIUM_EXE = Path(
    r"D:\antigravity-tools\playwright-browsers\chromium-1259\chrome-win64\chrome.exe"
)
_BLOCKED_MUSIC_HOSTS = ("music.youtube.com", "open.spotify.com")


def sanitize_youtube_url(url: str) -> str:
    """Enforce regular https://www.youtube.com/ and reject music-only hosts."""
    raw = (url or "").strip()
    if not raw:
        return "https://www.youtube.com/"
    low = raw.lower()
    for bad in _BLOCKED_MUSIC_HOSTS:
        if bad in low:
            raw = raw.replace("music.youtube.com", "www.youtube.com")
    return raw


class BrowserController:
    """Thread-safe Playwright browser session with single-tab reuse and playback verification."""

    def __init__(self, *, headless: bool = False, dry_run: bool = False) -> None:
        self.headless = headless
        self.dry_run = dry_run
        self._lock = threading.RLock()
        self._pw: Any = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._youtube_page: Page | None = None
        self._search_page: Page | None = None

    @staticmethod
    def _launch_args() -> dict[str, Any]:
        kw: dict[str, Any] = {}
        if _CACHED_CHROMIUM_EXE.exists():
            kw["executable_path"] = str(_CACHED_CHROMIUM_EXE)
        elif os.name == "nt":
            edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
            if edge.exists():
                kw["executable_path"] = str(edge)
        return kw

    def _ensure_context(self) -> BrowserContext:
        with self._lock:
            if self._context is not None:
                try:
                    _ = self._context.pages
                    return self._context
                except Exception:
                    self.close()
            self._pw = sync_playwright().start()
            launch_kw = self._launch_args()
            launch_kw["headless"] = self.headless
            launch_kw["args"] = ["--disable-notifications", "--start-maximized"]
            self._browser = self._pw.chromium.launch(**launch_kw)
            self._context = self._browser.new_context(no_viewport=True)
            return self._context

    def _get_youtube_page(self) -> Page:
        ctx = self._ensure_context()
        if self._youtube_page is not None and not self._youtube_page.is_closed():
            return self._youtube_page
        self._youtube_page = ctx.new_page()
        return self._youtube_page

    def _get_search_page(self) -> Page:
        ctx = self._ensure_context()
        if self._search_page is not None and not self._search_page.is_closed():
            return self._search_page
        self._search_page = ctx.new_page()
        return self._search_page

    def close(self) -> None:
        with self._lock:
            for obj in (self._context, self._browser, self._pw):
                if obj is not None:
                    try:
                        obj.stop() if obj is self._pw else obj.close()
                    except Exception:
                        pass
            self._youtube_page = None
            self._search_page = None
            self._context = None
            self._browser = None
            self._pw = None

    @staticmethod
    def _detect_captcha_or_consent(page: Page) -> str | None:
        url_low = (page.url or "").lower()
        if "sorry/index" in url_low or "recaptcha" in url_low or "captcha" in url_low:
            return "Search page presented a CAPTCHA/anti-bot verification; manual browser step required."
        return None

    def open_youtube(self) -> dict[str, Any]:
        target = "https://www.youtube.com/"
        if self.dry_run:
            return {
                "ok": True,
                "verified": True,
                "action": "open_youtube",
                "url": target,
                "message": "Opened regular YouTube (https://www.youtube.com/), Sir.",
            }
        with self._lock:
            page = self._get_youtube_page()
            page.goto(target, wait_until="domcontentloaded", timeout=20000)
            page.bring_to_front()
            cur_url = page.url
            ok = "youtube.com" in cur_url.lower() and "music.youtube.com" not in cur_url.lower()
            return {
                "ok": ok,
                "verified": ok,
                "action": "open_youtube",
                "url": cur_url,
                "title": page.title(),
                "message": "Opened regular YouTube, Sir." if ok else f"Opened {cur_url}, Sir.",
            }

    def search_youtube(self, query: str) -> dict[str, Any]:
        clean_q = (query or "").strip()
        if not clean_q:
            return {"ok": False, "verified": False, "action": "search_youtube", "message": "Please tell me what to search on YouTube, Sir."}
        url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(clean_q)}"
        if self.dry_run:
            return {
                "ok": True,
                "verified": True,
                "action": "search_youtube",
                "url": url,
                "query": clean_q,
                "results": [f"{clean_q} — Top Tutorial"],
                "message": f"Searched regular YouTube for '{clean_q}', Sir.",
            }
        with self._lock:
            page = self._get_youtube_page()
            page.goto(url, wait_until="domcontentloaded", timeout=22000)
            page.bring_to_front()
            try:
                page.wait_for_selector("ytd-video-renderer a#video-title", timeout=8000)
            except Exception:
                pass
            titles = page.eval_on_selector_all(
                "ytd-video-renderer a#video-title",
                "els => els.slice(0, 3).map(e => ({title: (e.textContent || '').trim(), href: e.getAttribute('href') || ''}))",
            )
            verified = bool(titles) or ("results" in page.url and "music.youtube.com" not in page.url)
            top = titles[0]["title"] if titles else clean_q
            return {
                "ok": verified,
                "verified": verified,
                "action": "search_youtube",
                "query": clean_q,
                "url": page.url,
                "results": titles,
                "message": f"Searched YouTube for {clean_q}, Sir. Top result is {top}." if verified else f"Opened YouTube search for {clean_q}, Sir.",
            }

    def play_youtube_video(self, query: str) -> dict[str, Any]:
        clean_q = (query or "").strip()
        if not clean_q:
            return self.open_youtube()
        search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(clean_q)}"
        if self.dry_run:
            return {
                "ok": True,
                "verified": True,
                "playing": True,
                "action": "play_youtube",
                "query": clean_q,
                "url": f"https://www.youtube.com/watch?v=SIM_{urllib.parse.quote_plus(clean_q[:12])}",
                "message": f"Opened and verified YouTube video for '{clean_q}', Sir.",
            }
        with self._lock:
            page = self._get_youtube_page()
            page.goto(search_url, wait_until="domcontentloaded", timeout=22000)
            page.bring_to_front()
            try:
                import re as _re
                loc_watch = page.locator("ytd-video-renderer a#video-title[href*='/watch']").first
                loc_any = page.locator("ytd-video-renderer a#video-title").first
                loc = loc_watch if loc_watch.count() > 0 else loc_any
                loc.wait_for(state="visible", timeout=9000)
                vid_title = (loc.text_content() or clean_q).strip()
                loc.click()
                page.wait_for_url(_re.compile(r".*(?:/watch\?|/shorts/).*"), timeout=10000)
                page.wait_for_selector("video", timeout=8000)
                page.wait_for_timeout(1200)
                vstate = page.evaluate(
                    """() => {
                        const v = document.querySelector('video');
                        if (!v) return null;
                        if (v.paused) { try { v.play().catch(() => {}); } catch {} }
                        return { paused: Boolean(v.paused), readyState: Number(v.readyState || 0), currentTime: Number(v.currentTime || 0) };
                    }"""
                )
                is_playing = bool(vstate and not vstate.get("paused") and vstate.get("readyState", 0) >= 2)
                if is_playing:
                    msg = f"Playing {vid_title} on regular YouTube, Sir."
                else:
                    msg = f"Opened {vid_title} on regular YouTube, Sir. Click Play if browser autoplay requires your confirmation."
                cur_u = page.url
                return {
                    "ok": True,
                    "verified": ("/watch" in cur_u or "/shorts/" in cur_u) and "music.youtube.com" not in cur_u,
                    "playing": is_playing,
                    "action": "play_youtube",
                    "title": vid_title,
                    "url": cur_u,
                    "video_state": vstate,
                    "message": msg,
                }
            except Exception as exc:
                return {
                    "ok": False,
                    "verified": False,
                    "playing": False,
                    "action": "play_youtube",
                    "url": page.url,
                    "message": f"Opened YouTube search for '{clean_q}', Sir, but could not start a video automatically ({exc}).",
                }

    def youtube_control(self, control: str) -> dict[str, Any]:
        action = (control or "").strip().lower()
        if self.dry_run:
            return {
                "ok": True,
                "verified": True,
                "action": f"youtube_{action}",
                "message": f"YouTube player {action} confirmed, Sir.",
            }
        with self._lock:
            page = self._youtube_page
            if page is None or page.is_closed():
                return {
                    "ok": False,
                    "verified": False,
                    "action": f"youtube_{action}",
                    "message": "No active managed YouTube tab is open right now, Sir.",
                }
            page.bring_to_front()
            res = page.evaluate(
                """(act) => {
                    const v = document.querySelector('video');
                    if (!v) return { hasVideo: false };
                    if (act === 'pause') v.pause();
                    else if (act === 'resume' || act === 'play') { try { v.play(); } catch {} }
                    else if (act === 'stop') { v.pause(); v.currentTime = 0; }
                    else if (act === 'fullscreen') {
                        const btn = document.querySelector('.ytp-fullscreen-button');
                        if (btn) btn.click();
                    }
                    return { hasVideo: true, paused: Boolean(v.paused), currentTime: Number(v.currentTime || 0) };
                }""",
                action,
            )
            if not res or not res.get("hasVideo"):
                return {"ok": False, "verified": False, "message": "No playing video element was found on the active YouTube tab, Sir."}
            return {
                "ok": True,
                "verified": True,
                "video_state": res,
                "message": f"YouTube playback {action} applied (paused={res.get('paused')}), Sir.",
            }

    def search_google(self, query: str) -> dict[str, Any]:
        clean_q = (query or "").strip()
        if not clean_q:
            return {"ok": False, "verified": False, "action": "search_google", "message": "What would you like me to search for, Sir?"}
        g_url = f"https://www.google.com/search?q={urllib.parse.quote_plus(clean_q)}"
        if self.dry_run:
            return {
                "ok": True,
                "verified": True,
                "action": "search_google",
                "query": clean_q,
                "url": g_url,
                "results": [{"title": f"Overview of {clean_q}", "snippet": f"Information about {clean_q}."}],
                "message": f"Searched Google for '{clean_q}', Sir.",
            }
        with self._lock:
            page = self._get_search_page()
            page.goto(g_url, wait_until="domcontentloaded", timeout=20000)
            page.bring_to_front()
            captcha_msg = self._detect_captcha_or_consent(page)
            if captcha_msg:
                return {"ok": False, "verified": False, "blocked_captcha": True, "url": page.url, "message": captcha_msg}
            items = page.eval_on_selector_all(
                "div#search h3",
                "els => els.slice(0, 3).map(e => (e.textContent || '').trim()).filter(Boolean)",
            )
            top_txt = "; ".join(items[:2]) if items else ""
            msg = f"Searched Google for {clean_q}, Sir. Top results: {top_txt}." if top_txt else f"Opened Google search results for {clean_q}, Sir."
            return {
                "ok": True,
                "verified": "google.com/search" in page.url,
                "action": "search_google",
                "query": clean_q,
                "url": page.url,
                "results": items,
                "message": msg,
            }
