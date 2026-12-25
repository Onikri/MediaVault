exports.revealReader=async page=>{
 const reader=page.locator('.immersive-reader').last(),stage=reader.locator('.immersive-stage');
 await stage.waitFor();
 if(await reader.getAttribute('data-chrome')!=='true'){
  // Embedded readers may still be below the fold after a chapter is reselected.
  // Hover the stage, not the outer shell or a control covering its edge.
  await stage.scrollIntoViewIfNeeded();
  const point=await page.waitForFunction(node=>{
   const r=node.getBoundingClientRect();
   const xs=[r.left+r.width/2,r.right-30,r.right-60];
   const ys=[r.top+24,r.top+44,r.top+r.height/2];
   for(const y of ys)for(const x of xs){
    if(x>0&&x<innerWidth&&y>0&&y<innerHeight&&(y-r.top<65||r.right-x<84)&&node.contains(document.elementFromPoint(x,y)))return {x,y};
   }
   return null;
  },await stage.elementHandle());
  const {x,y}=await point.jsonValue();
  await point.dispose();
  await page.mouse.move(x, y, {steps:2});
  await reader.and(page.locator('[data-chrome="true"]')).waitFor();
 }
 await exports.openDockRow(page);
};

exports.startTranslation=async page=>{await exports.revealReader(page);await page.waitForFunction(()=>document.querySelector('.reader-page-image img')?.naturalWidth>0);await exports.revealReader(page);const button=page.getByRole('button',{name:'Перевести страницу на русский',exact:true});await button.first().waitFor();await button.first().click();};

// Phones show settings as a bottom sheet without a close button: it closes by
// a tap outside (or a pull down). Wider screens keep the button.
exports.closeReaderPanel=async(page,name='Закрыть настройки читалки')=>{const panel=page.locator('.reader-panel').first();if(!await panel.evaluate(node=>node.classList.contains('is-sheet')).catch(()=>false)){await page.getByRole('button',{name,exact:true}).click();return;}const edge=await panel.boundingBox();if(edge.y>40)await page.mouse.click(edge.x+edge.width/2,edge.y-28);await panel.waitFor({state:'detached',timeout:1500}).catch(async()=>{await page.keyboard.press('Escape');await panel.waitFor({state:'detached'});});};
exports.closeReaderSettings=page=>exports.closeReaderPanel(page);

// The dock folds its secondary buttons (pages, arrows in full screen, save, share, debug).
exports.openDockRow=async page=>{const dock=page.locator('.immersive-reader').last().locator('.reader-dock');const more=dock.locator('.rd-more').first();if(await more.isVisible().catch(()=>false)){if(await more.getAttribute('aria-expanded')!=='true'){await more.click();await page.waitForTimeout(450);}return;}const glass=dock.locator('.rd-tools,.rd-bar').last();if(await glass.count()){await glass.scrollIntoViewIfNeeded().catch(()=>{});const box=await glass.boundingBox();if(box){await page.mouse.move(box.x+box.width-24,box.y+Math.min(box.height-20,box.height/2));await page.waitForTimeout(450);}}};
