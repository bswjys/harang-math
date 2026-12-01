#!/usr/bin/env python3
"""공부하랑핑 v11 라이브 확인 — https://bswjys.github.io/harang-math/
 · 받아쓰기 정답 보기 ↔ 숨기기 토글 (실제 배포본)
 · MP3 200 OK · 잘린 길이(받아쓰기 ~1.9s, 영어 낱말 ~0.8s) · 재생 끝나면 표시 해제
 · noindex · robots.txt · 서비스워커 v11 · 콘솔 오류 0 · 스크린샷
"""
import asyncio, os
from playwright.async_api import async_playwright

BASE = 'https://bswjys.github.io/harang-math/'
SHOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..',
                                    'downloads', 'harang_v11', 'live'))
os.makedirs(SHOT, exist_ok=True)
results = []


def log(name, ok, detail=''):
    results.append((name, ok, detail))
    print(('PASS' if ok else 'FAIL'), '|', name, '|', detail)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                                  locale='ko-KR', is_mobile=True, has_touch=True)
        page = await ctx.new_page()
        errs, status = [], {}
        page.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: errs.append('pageerror: ' + str(e)))
        page.on('response', lambda r: status.__setitem__(r.url, r.status) if '/audio/' in r.url else None)
        await page.goto(BASE + '?test=1&v=11&cb=' + str(os.getpid()), wait_until='load')
        await page.evaluate('localStorage.clear()')
        await page.reload(wait_until='load')
        await page.wait_for_selector('.subj-tab', timeout=20000)
        await page.wait_for_timeout(1000)

        log('라이브 열림', '공부하랑핑' in await page.title(), await page.title())

        html = await page.evaluate("fetch('index.html', {cache:'no-store'}).then(r => r.text()).catch(() => '')")
        sw_txt = await page.evaluate("fetch('sw.js', {cache:'no-store'}).then(r => r.text()).catch(() => '')")
        log('에셋 v=11', 'styles.css?v=11' in html and 'dict.js?v=11' in html and 'eng.js?v=11' in html, 'index.html')
        log('서비스워커 v11', 'harang-math-v11' in sw_txt, sw_txt.split('\n')[1][:48])
        log('noindex 메타', 'noindex' in html, 'meta robots')
        robots = await page.evaluate("fetch('robots.txt').then(r => r.text()).catch(() => '')")
        log('robots.txt 막음', 'Disallow: /' in robots, robots.strip().replace('\n', ' · '))

        # 받아쓰기 탭
        await page.evaluate("__harang.subject('dict')")
        await page.wait_for_timeout(400)
        ui = await page.evaluate('__harang.dict.answerUI')
        log('처음 "정답 보기 👀"', ui['showBtnText'].strip() == '정답 보기 👀' and ui['boxHidden'], ui['showBtnText'])
        await page.screenshot(path=SHOT + '/live-1-before.png')

        await page.click('#dictShowAnswer')
        await page.wait_for_timeout(300)
        ui = await page.evaluate('__harang.dict.answerUI')
        cur = await page.evaluate('__harang.dict.item')
        log('누르면 "정답 숨기기 🙈" + 정답 펼침',
            ui['showBtnText'].strip() == '정답 숨기기 🙈' and not ui['boxHidden'] and not ui['paperHidden']
            and cur['text'].replace(' ', '') in ui['paperText'].replace(' ', ''), ui['paperText'])
        await page.screenshot(path=SHOT + '/live-2-shown.png')

        await page.click('#dictShowAnswer')
        await page.wait_for_timeout(300)
        ui = await page.evaluate('__harang.dict.answerUI')
        log('한 번 더 누르면 제자리에서 숨김 (채점 버튼 유지)',
            ui['showBtnText'].strip() == '정답 보기 👀' and ui['paperHidden'] and ui['tipHidden']
            and ui['paperText'].strip() == '' and not ui['gradeHidden'], f"gradeHidden={ui['gradeHidden']}")
        await page.screenshot(path=SHOT + '/live-3-hidden.png')

        # 숨긴 채로 채점 → 감 +1, 다음 문장은 초기화
        o1 = await page.evaluate('state.orange')
        await page.click('#dictMarkRight')
        await page.wait_for_timeout(400)
        o2 = await page.evaluate('state.orange')
        log('숨긴 뒤 채점 정상 (+1)', o2 == o1 + 1, f'{o1} → {o2}')
        await page.screenshot(path=SHOT + '/live-4-graded.png')
        await page.click('#dictNext')
        await page.wait_for_timeout(400)
        ui = await page.evaluate('__harang.dict.answerUI')
        log('다음 문장은 다시 "정답 보기 👀"', ui['showBtnText'].strip() == '정답 보기 👀' and ui['boxHidden'], ui['showBtnText'])

        # 음성
        await page.click('#dictNext')   # 1회 2번
        await page.wait_for_timeout(300)
        src = await page.evaluate('__harang.dict.audioSrc()')
        await page.click('#listenNormal')
        await page.wait_for_timeout(300)
        log('받아쓰기 재생 시작', await page.evaluate('__harang.dict.listening') == 'normal',
            await page.evaluate("document.getElementById('listenNormal').textContent"))
        for _ in range(40):
            await page.wait_for_timeout(150)
            if await page.evaluate('__harang.dict.listening') == '':
                break
        log('받아쓰기 재생 끝 → 표시 즉시 해제', await page.evaluate('__harang.dict.listening') == '',
            await page.evaluate("document.getElementById('listenNormal').textContent"))
        d = await page.evaluate("""(async () => {
          const a = new Audio(__harang.dict.audioSrc());
          await new Promise(r => { a.onloadedmetadata = r; a.onerror = r; setTimeout(r, 6000); });
          return a.duration;
        })()""")
        log('받아쓰기 MP3 길이(꼬리 정리)', 1.0 < (d or 0) < 2.6, f'{d}s · {src}')

        # 영어
        await page.evaluate("__harang.subject('eng')")
        await page.wait_for_timeout(500)
        ed = await page.evaluate("""(async () => {
          const a = new Audio(__harang.eng.audioSrc());
          await new Promise(r => { a.onloadedmetadata = r; a.onerror = r; setTimeout(r, 6000); });
          return a.duration;
        })()""")
        log('영어 낱말 MP3 길이(꼬리 정리)', 0.4 < (ed or 0) < 1.6, f'{ed}s')
        await page.click('#engListenNormal')
        await page.wait_for_timeout(300)
        log('영어 재생 시작', await page.evaluate('__harang.eng.listening') == 'normal', '')
        for _ in range(40):
            await page.wait_for_timeout(150)
            if await page.evaluate('__harang.eng.listening') == '':
                break
        log('영어 재생 끝 → 표시 해제', await page.evaluate('__harang.eng.listening') == '', '')
        await page.screenshot(path=SHOT + '/live-5-eng.png')

        bad = {u: s for u, s in status.items() if s not in (200, 206)}
        log('오디오 200/206', bool(status) and not bad, f'{len(status)}건 · 비정상 {bad}')
        log('콘솔 오류 0', not errs, errs[:3])
        over = await page.evaluate('document.documentElement.scrollWidth - window.innerWidth')
        log('가로 넘침 0', over <= 0, f'{over}px')
        await b.close()

    fails = [r for r in results if not r[1]]
    print(f'\n{len(results) - len(fails)}/{len(results)} 통과')
    return 1 if fails else 0


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
