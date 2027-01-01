import os,json,sys,subprocess
import numpy as np
from playwright.sync_api import sync_playwright
for w in (70,80):
    with np.load(f"work/dispatch/reference{w}.npz") as z:
        users=z["uid"]
        a,b,c=(z[x] for x in "abc")
    tests=[]
    for i in [int(np.argmax(c[:,0]>0)),int(np.argmin(c[:,0])),len(users)//2,len(users)-1]:
        uid=int(users[i])
        for k,v in zip("ABC",(a,b,c)):
            tests.append((dict(uid=uid,policy=k,preview=k=="C"),[int(x) for x in v[i] if x>0]))
        if c[i,0]>0:
            tests.append((dict(uid=uid,hidden=[int(c[i,0])],preview=True),[int(x) for x in c[i,1:] if x>0]))
    p=subprocess.run([sys.executable,"-B","discovery/mac_candidate.py","ask",sys.argv[1],str(w)],text=True,input="".join(json.dumps(q)+"\n" for q,_ in tests),capture_output=True)
    if p.returncode:
        print("candidate process failed")
        raise SystemExit(p.returncode)
    pages=[]
    for (q,exp),line in zip(tests,p.stdout.splitlines(),strict=True):
        result=json.loads(line)
        assert result.get("source")=="rebuild" and result["edition"]=="ml32-mac-rebuild-1" and result["movies"]==exp, result.get("error")
        if q.get("preview"):
            pages.append((result["html"],len(exp)))
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ["CHROMIUM"])
        page=browser.new_page(viewport={"width":390,"height":844})
        errors=[]
        page.on("pageerror",lambda e:errors.append("script"))
        page.on("request",lambda e:errors.append("request"))
        swaps=0
        for html,n in pages:
            page.goto("about:blank")
            page.set_content(html)
            assert "ml32-mac-rebuild-1" in page.inner_text("#meta")
            before=page.locator("li").all_text_contents()
            assert len(before)==n,(len(before),n)
            btn=page.locator("button")
            if btn.is_enabled():
                btn.click()
                after=page.locator("li").all_text_contents()
                assert after != before and after[:-1] == before[:-1]
                btn.click()
                assert page.locator("li").all_text_contents()==before
                swaps+=1
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        browser.close()
        assert not errors
        print("PASS",w,len(tests),len(pages),swaps)
