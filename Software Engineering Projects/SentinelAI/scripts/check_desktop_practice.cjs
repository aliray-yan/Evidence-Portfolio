// Verifies the isolated saved exercise on this workstation without recording a case decision.
const {chromium,expect}=require('@playwright/test');
const url='http://localhost:8032', id='SA-26-9D154C8C';
async function check(){
  const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||undefined});
  try{
    const page=await browser.newPage();
    const reference=url+'/api/practice-reference/'+id;
    expect((await page.request.get(reference)).status()).toBe(401);
    await page.goto(url+'/cases/'+id);
    await page.getByLabel('Workspace role').selectOption('demo-supervisor');
    await page.getByRole('button',{name:'Enter demonstration'}).click();
    const video=page.getByLabel('Case evidence video');
    await expect(video).toBeVisible();
    expect(new URL(page.url()).pathname).toBe('/cases/'+id);
    await expect(page.getByText(/Media conversion failed/)).toHaveCount(0);
    await page.getByRole('button',{name:'View clear staged recording'}).click();
    const clear=page.getByLabel('Clear staged research recording');
    await expect(clear).toBeVisible();
    for(const player of [video,clear]){
      await player.evaluate(v=>{v.muted=true;return v.play();});
      await expect.poll(()=>player.evaluate(v=>v.currentTime)).toBeGreaterThan(.1);
      await player.evaluate(v=>v.pause());
    }
    const durations=await Promise.all([video,clear].map(v=>v.evaluate(e=>e.duration)));
    await page.getByRole('button',{name:'Close staged recording'}).click();
    await expect(clear).toHaveCount(0);
    const citizen=await browser.newContext();
    const sign=await citizen.request.post(url+'/api/auth/demo',{data:{user_id:'demo-citizen'}});
    expect(sign.status()).toBe(200);
    expect((await citizen.request.get(reference)).status()).toBe(403);
    console.log(JSON.stringify({direct_sign_in:true,protected_seconds:durations[0],reference_seconds:durations[1],
      warning_cleared:true,anonymous_denied:true,citizen_denied:true}));
  }finally{await browser.close();}
}
check().catch(error=>{console.error(error);process.exitCode=1;});
