#!/usr/bin/env python3
"""공부하랑핑 v11 — 받아쓰기 정답 보기↔숨기기 토글 · 음성 다듬기 검증 (로컬)

 · 정답 보기 → 종이·팁·채점 버튼 표시, 버튼 라벨 '정답 숨기기 🙈'
 · 한 번 더 누르면 제자리에서 종이·팁만 접힘(채점 버튼은 유지)
 · 채점해도 감은 한 번만, 정답 숨김이 채점·기록에 영향 없음
 · 다음/이전 문장으로 가면 다시 '정답 보기 👀' 상태로 초기화
 · MP3 재생: 200 OK · 재생 중 표시 · 재생 끝나면 표시가 바로 풀림 · 연타 시 겹침 없음
 · 콘솔 오류 0 · 가로 넘침 0 · 390px 스크린샷
명령: python3 .dev/test_v11.py
"""
import asyncio, functools, http.server, os, socketserver, threading

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
SHOT = os.path.abspath(os.path.join(ROOT, '..', '..', 'downloads', 'harang_v11')) + '/'
os.makedirs(SHOT, exist_ok=True)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def start_server():
    handler = functools.partial(Quiet, directory=ROOT)
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_address[1]}/index.html?test=1"


from playwright.async_api import async_playwright

report = []


def ok(cond, msg):
    report.append(("PASS" if cond else "FAIL", msg))
    print(("PASS" if cond else "FAIL"), "|", msg)


async def main():
    url = start_server()
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                  locale="ko-KR", is_mobile=True, has_touch=True)
        page = await ctx.new_page()
        errors, audio_reqs, audio_status = [], [], {}
        page.on("console", lambda m: errors.append(f"{m.type}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        def on_req(r):
            if "/audio/" in r.url:
                audio_reqs.append(r.url)

        def on_resp(r):
            if "/audio/" in r.url:
                audio_status[r.url] = r.status

        page.on("request", on_req)
        page.on("response", on_resp)

        await page.goto(url, wait_until="load")
        await page.evaluate("localStorage.clear()")
        await page.reload(wait_until="load")
        await page.wait_for_timeout(500)
        await page.evaluate("__harang.subject('dict')")
        await page.wait_for_timeout(300)

        # 1) 처음 상태
        ui = await page.evaluate("__harang.dict.answerUI")
        ok(ui["showBtnText"].strip() == "정답 보기 👀", f"처음 버튼 라벨 {ui['showBtnText']!r}")
        ok(ui["boxHidden"] is True, f"처음엔 정답 상자 숨김 (boxHidden={ui['boxHidden']})")

        await page.screenshot(path=SHOT + "v11-1-before.png", full_page=False)

        # 2) 정답 보기
        await page.evaluate("__harang.dict.toggleAnswer()")
        await page.wait_for_timeout(220)
        ui = await page.evaluate("__harang.dict.answerUI")
        cur = await page.evaluate("__harang.dict.item")
        ok(ui["showBtnText"].strip() == "정답 숨기기 🙈", f"편 뒤 라벨 {ui['showBtnText']!r}")
        ok(ui["boxHidden"] is False and ui["paperHidden"] is False, f"정답 펼침 {ui}")
        ok(cur["text"].replace(" ", "") in ui["paperText"].replace(" ", ""), f"정답 글자 일치 {ui['paperText']!r}")
        ok(ui["gradeHidden"] is False, "채점 버튼 함께 표시")
        await page.screenshot(path=SHOT + "v11-2-shown.png", full_page=False)

        # 3) 다시 눌러 숨기기 (제자리)
        await page.evaluate("__harang.dict.toggleAnswer()")
        await page.wait_for_timeout(220)
        ui = await page.evaluate("__harang.dict.answerUI")
        ok(ui["showBtnText"].strip() == "정답 보기 👀", f"숨긴 뒤 라벨 {ui['showBtnText']!r}")
        ok(ui["paperHidden"] is True and ui["tipHidden"] is True, "종이·팁 접힘")
        ok(ui["paperText"].strip() == "", f"숨긴 동안 정답 글자 남지 않음 {ui['paperText']!r}")
        ok(ui["gradeHidden"] is False and ui["boxHidden"] is False, "채점 버튼은 제자리에 남음")
        scrolled = await page.evaluate("(() => { const b=document.getElementById('dictShowAnswer'); const r=b.getBoundingClientRect(); return {top:Math.round(r.top), bottom:Math.round(r.bottom), h:window.innerHeight}; })()")
        ok(scrolled["top"] >= 0 and scrolled["bottom"] <= scrolled["h"], f"버튼이 화면 안에 그대로 (스크롤 튐 없음) {scrolled}")
        await page.screenshot(path=SHOT + "v11-3-hidden.png", full_page=False)

        # 4) 숨긴 채로 채점 → 감 1, 정답 다시 보이고 다음 문장은 초기화
        orange_before = await page.evaluate("state.orange")
        await page.evaluate("document.getElementById('dictMarkRight').click()")
        await page.wait_for_timeout(350)
        res = await page.evaluate("__harang.dict.result")
        orange_after = await page.evaluate("state.orange")
        ui = await page.evaluate("__harang.dict.answerUI")
        ok(bool(res and res["good"]), f"숨긴 뒤 채점 정상 {res}")
        ok(orange_after == orange_before + 1, f"감 1개만 ( {orange_before} → {orange_after} )")
        ok(ui["showBtnHidden"] is True, "채점 뒤엔 정답 버튼 숨김")
        await page.screenshot(path=SHOT + "v11-4-graded.png", full_page=False)

        await page.evaluate("__harang.dict.next()")
        await page.wait_for_timeout(300)
        ui = await page.evaluate("__harang.dict.answerUI")
        ok(ui["showBtnText"].strip() == "정답 보기 👀" and ui["boxHidden"] is True, f"다음 문장에서 초기화 {ui}")

        # 5) 여러 번 빠르게 토글해도 상태가 어긋나지 않음
        for _ in range(5):
            await page.evaluate("__harang.dict.toggleAnswer()")
        await page.wait_for_timeout(200)
        ui = await page.evaluate("__harang.dict.answerUI")
        st = await page.evaluate("__harang.dict.answerShown")
        ok(st is True and ui["showBtnText"].strip() == "정답 숨기기 🙈" and ui["boxHidden"] is False, f"홀수 번 토글 = 펼침 {st} {ui['showBtnText']!r}")
        await page.evaluate("__harang.dict.hideAnswer()")

        # 6) 음성 재생 — MP3 200 OK · 재생 중 표시 → 끝나면 자동 해제
        await page.evaluate("__harang.dict.listen(false)")
        await page.wait_for_timeout(300)
        listening = await page.evaluate("__harang.dict.listening")
        label = await page.evaluate("document.getElementById('listenNormal').textContent")
        ok(listening == "normal" and "멈추기" in label, f"재생 중 표시 {listening!r} {label!r}")
        # 재생이 끝날 때까지 (잘린 파일이라 2초 안)
        for _ in range(30):
            await page.wait_for_timeout(120)
            if await page.evaluate("__harang.dict.listening") == "":
                break
        listening = await page.evaluate("__harang.dict.listening")
        label = await page.evaluate("document.getElementById('listenNormal').textContent")
        ok(listening == "" and "듣기" in label, f"재생 끝나면 바로 해제 {listening!r} {label!r}")

        meta = await page.evaluate("""(async () => {
          const a = new Audio(__harang.dict.audioSrc());
          await new Promise((res) => { a.onloadedmetadata = res; a.onerror = res; setTimeout(res, 4000); });
          return { dur: a.duration, src: a.currentSrc };
        })()""")
        ok(1000 < (meta.get("dur") or 0) * 1000 < 2600, f"받아쓰기 MP3 길이 {meta.get('dur')}")

        # 7) 천천히 듣기 속도 0.72
        await page.evaluate("__harang.dict.listen(true)")
        await page.wait_for_timeout(400)
        pb = await page.evaluate("__harang.dict.playback")
        await page.screenshot(path=SHOT + "v11-5-playing.png", full_page=False)
        ok(bool(pb) and abs((pb.get("rate") or 0) - 0.72) < 0.01, f"천천히 0.72배 {pb}")
        await page.evaluate("__harang.dict.stop()")

        # 8) 영어: 낱말 소리 길이가 짧아졌고 재생·해제 정상
        await page.evaluate("__harang.subject('eng')")
        await page.wait_for_timeout(400)
        emeta = await page.evaluate("""(async () => {
          const a = new Audio(__harang.eng.audioSrc());
          await new Promise((res) => { a.onloadedmetadata = res; a.onerror = res; setTimeout(res, 4000); });
          return { dur: a.duration };
        })()""")
        ok(0.4 < (emeta.get("dur") or 0) < 1.6, f"영어 낱말 MP3 길이 {emeta.get('dur')}")
        await page.evaluate("__harang.eng.listen(false)")
        await page.wait_for_timeout(250)
        ok(await page.evaluate("__harang.eng.listening") == "normal", "영어 재생 중 표시")
        for _ in range(30):
            await page.wait_for_timeout(120)
            if await page.evaluate("__harang.eng.listening") == "":
                break
        ok(await page.evaluate("__harang.eng.listening") == "", "영어도 재생 끝나면 해제")
        await page.screenshot(path=SHOT + "v11-6-eng.png", full_page=False)

        # 9) 오디오 요청 상태 · 콘솔 오류 · 넘침
        bad = {u: s for u, s in audio_status.items() if s not in (200, 206)}
        ok(not bad, f"오디오 응답 200/206 ({len(audio_status)}건, 비정상 {bad})")
        ok(not errors, f"콘솔 오류 {errors}")
        overflow = await page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        ok(overflow <= 0, f"가로 넘침 {overflow}px")

        # 10) 화면 고정 설정 유지
        vp = await page.evaluate("document.querySelector('meta[name=viewport]').content")
        ok("user-scalable=no" in vp and "maximum-scale=1.0" in vp, f"viewport 고정 {vp}")
        robots = await page.evaluate("document.querySelector('meta[name=robots]') ? document.querySelector('meta[name=robots]').content : ''")
        ok("noindex" in robots, f"noindex {robots}")
        sw = await page.evaluate("fetch('sw.js').then(r => r.text())")
        ok("harang-math-v11" in sw, "서비스워커 캐시 v11")

        await b.close()

    print()
    fails = [r for r in report if r[0] == "FAIL"]
    print(f"{len(report) - len(fails)}/{len(report)} 통과")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
