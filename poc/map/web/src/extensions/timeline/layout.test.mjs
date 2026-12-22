import { chromium } from '@playwright/test';
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
const css=readFileSync(new URL('./style.css',import.meta.url),'utf8');
const browser=await chromium.launch({channel:'chrome',headless:true});
try {
 const page=await browser.newPage({viewport:{width:1280,height:800}});
 await page.setContent(`<style>body{margin:0}#app{position:relative;height:230px}footer{position:absolute;bottom:0;height:33px}#extension-shell{position:absolute;top:80px;right:145px;width:320px;overflow:auto}button{height:48px}</style><div id="app" class="layout-app" data-replay-mode="active"><div id="timeline" hidden></div><section id="extension-shell"><div style="height:900px">Timeline phases</div><button>Restore baseline</button></section><footer>Map attribution retained</footer></div>`);
 await page.addStyleTag({content:css});
 const bounds=await page.evaluate(()=>{
  const footer=document.querySelector('footer').getBoundingClientRect();
  const shell=document.querySelector('#extension-shell');
  shell.style.maxHeight=`${footer.top-shell.getBoundingClientRect().top-12}px`;
  return {footerTop:footer.top,footerBottom:footer.bottom,panelHeight:shell.getBoundingClientRect().height};
 });
 assert.equal(bounds.footerBottom,800);assert.equal(bounds.footerTop,767);assert.ok(bounds.panelHeight>600);
 await page.getByRole('button',{name:'Restore baseline'}).focus();
 const button=await page.getByRole('button').boundingBox(); assert.ok(button.y+button.height<bounds.footerTop);
 assert.ok(await page.getByText('Map attribution retained').isVisible());
 await page.evaluate(()=>delete document.querySelector('#app').dataset.replayMode);
 assert.equal(await page.locator('footer').evaluate(e=>getComputedStyle(e).position),'absolute');
 console.log('Desktop replay footer boundary, reachable controls, attribution and exit restoration passed');
} finally {await browser.close();}
