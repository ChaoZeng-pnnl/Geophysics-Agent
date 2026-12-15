import sys, time
from playwright.sync_api import sync_playwright
out = sys.argv[1]
Q = ("For the ZnBr2 injection on column OM01, plot the imaginary conductivity at 1 Hz through time for the three "
     "electrode pairs, and tell me what the literature says causes the rise during the injection, with citations.")
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
    pg.goto("https://geophysics.pnnl.gov/sip-frontend/", timeout=60000)
    ta = pg.wait_for_selector("textarea", timeout=90000); pg.wait_for_timeout(2000)
    ta.fill(Q); pg.keyboard.press("Enter")
    t0 = time.time(); done = False
    while time.time() - t0 < 900:
        pg.wait_for_timeout(15000)
        txt = pg.inner_text("body")
        busy = pg.query_selector('[data-testid="stStatusWidget"]') is not None
        print(f"{time.time()-t0:5.0f}s busy={busy} tool_calls={'Tool calls' in txt}", flush=True)
        if not busy and "Tool calls" in txt:
            done = True; break
    pg.wait_for_timeout(5000)
    pg.mouse.move(5, 5)   # keep the cursor out of the frame
    msgs = pg.query_selector_all('[data-testid="stChatMessage"]')
    print("messages", len(msgs), "done", done)
    main = pg.query_selector('section[data-testid="stMain"]') or pg.query_selector('[data-testid="stAppScrollToBottomContainer"]')
    h = pg.evaluate("(() => { const s=[...document.querySelectorAll('*')].filter(e=>e.scrollHeight>e.clientHeight+50 && getComputedStyle(e).overflowY.match(/auto|scroll/)); window.__sc=s.sort((a,b)=>b.scrollHeight-a.scrollHeight)[0]; return window.__sc ? window.__sc.scrollHeight : -1 })()")
    print("scroll height", h)
    y, k = 0, 0
    while y < h and k < 20:
        pg.evaluate(f"window.__sc.scrollTop = {y}"); pg.wait_for_timeout(800)
        pg.screenshot(path=f"{out}/ans_{k:02d}.png"); y += 700; k += 1
    open(f"{out}/answer.txt", "w").write(pg.inner_text("body"))
    b.close()
