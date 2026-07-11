import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox","--use-gl=swiftshader"])
        pg = await b.new_page(viewport={"width":1280,"height":900}, device_scale_factor=2)
        await pg.goto("http://localhost:8080/", wait_until="networkidle")
        await pg.wait_for_timeout(2500)  # let particles + count-ups animate
        await pg.screenshot(path="/workspace/chipmat_discovery/report/site_hero.png")
        # scroll to pipeline gates
        await pg.evaluate("document.querySelector('#how').scrollIntoView()")
        await pg.wait_for_timeout(1500)
        await pg.screenshot(path="/workspace/chipmat_discovery/report/site_pipeline.png")
        # scroll to email section
        await pg.evaluate("document.querySelector('#try').scrollIntoView()")
        await pg.wait_for_timeout(1200)
        await pg.screenshot(path="/workspace/chipmat_discovery/report/site_email.png")
        await b.close()
        print("screenshots saved")

asyncio.run(main())
