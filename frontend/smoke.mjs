import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {chromium} from 'playwright-core';

const base = process.env.ESTATEIQ_TEST_URL || 'http://127.0.0.1:4173';
const browserPath = process.env.ESTATEIQ_BROWSER_PATH;
const browser = await chromium.launch(browserPath ? {executablePath:browserPath, headless:true} : {channel:'chrome',headless:true});

try {
  const page = await browser.newPage({viewport:{width:1440,height:1000}});
  const failures = [];
  page.on('pageerror', error => failures.push(error.message));
  // Map data and interactivity are verified without external tile dependencies.
  await page.route('https://tile.openstreetmap.org/**', route => route.abort());
  await page.goto(base);
  await page.getByRole('heading', {name:'Find your market. Know its value.'}).waitFor();
  await page.getByText('United States · Typical home value', {exact:true}).waitFor();
  const background = await page.locator('.hero').evaluate(node => getComputedStyle(node).backgroundImage);
  assert.match(background,/home.jpg/);
  const mapPaths = page.locator('#markets .leaflet-overlay-pane path');
  await mapPaths.first().waitFor({state:'attached'});
  assert.equal(await mapPaths.count(),51);

  const filters=page.locator('#markets .filters');
  await filters.getByRole('option',{name:'Wyoming',exact:true}).waitFor({state:'attached'});
  assert.equal(await filters.getByLabel('State',{exact:true}).locator('option').count(),52);
  await filters.getByLabel('State',{exact:true}).selectOption('NJ');
  await filters.getByLabel('Local geography').selectOption('zip');
  await filters.getByLabel('Filter by name or ZIP').fill('08701');
  await filters.getByLabel('Market',{exact:true}).getByRole('option',{name:/08701/}).waitFor({state:'attached'});
  await filters.getByLabel('Market',{exact:true}).selectOption({label:'08701 · Ocean County'});
  await page.getByText('08701 · Typical home value',{exact:true}).waitFor();

  await page.getByRole('button',{name:'Search markets'}).click({trial:true});
  await page.getByLabel('Search a state, city, county, ZIP code or neighborhood').fill('New Jersey');
  await page.getByRole('button',{name:'Search markets'}).click();
  await page.getByRole('heading',{name:'Market search results'}).waitFor();
  await page.locator('.results').getByRole('button',{name:/New Jersey/}).first().click();
  await page.getByText('New Jersey · Typical home value',{exact:true}).waitFor();

  const estimate = page.locator('#estimate');
  await estimate.getByLabel('Valuation method').selectOption('current');
  await estimate.getByLabel('Building area (sq ft)').fill('1600');
  await estimate.getByLabel('Bedrooms').fill('3');
  await estimate.getByLabel('Bathrooms').fill('2');
  await estimate.getByRole('button',{name:'Check valuation'}).click();
  await estimate.getByRole('heading',{name:/Regional price indication/}).waitFor();
  await estimate.getByText(/Individual homes may sell/).waitFor();
  const regionalReport=page.waitForEvent('download');
  await estimate.getByRole('button',{name:'Download PDF'}).click();
  assert.equal((await regionalReport).suggestedFilename(),'estateiq-regional-valuation.pdf');

  await filters.getByLabel('State',{exact:true}).selectOption('IL');
  await page.getByText('Illinois \u00b7 Typical home value',{exact:true}).waitFor();
  await estimate.getByLabel('ZIP code, optional').fill('60614');
  await estimate.getByLabel('Building area (sq ft)').fill('1600');
  await estimate.getByLabel('Bedrooms').fill('3');
  await estimate.getByLabel('Bathrooms').fill('2');
  await estimate.getByLabel('Lot area (sq ft)').fill('5000');
  await estimate.getByLabel('Year built').fill('1985');
  await estimate.getByRole('button',{name:'Check valuation'}).click();
  const experimentalHeading = estimate.getByRole('heading',{name:/Experimental estimated price/});
  await experimentalHeading.waitFor();
  const firstEstimate = await experimentalHeading.textContent();
  await estimate.getByLabel('Building area (sq ft)').fill('2400');
  await estimate.getByRole('button',{name:'Check valuation'}).click();
  await experimentalHeading.waitFor();
  assert.notEqual(await experimentalHeading.textContent(),firstEstimate);
  const experimentalReport=page.waitForEvent('download');
  await estimate.getByRole('button',{name:'Download PDF'}).click();
  assert.equal((await experimentalReport).suggestedFilename(),'estateiq-experimental-valuation.pdf');

  const sales=page.locator('#sales');
  await sales.getByRole('button',{name:'View details'}).first().waitFor();
  await sales.getByRole('button',{name:'Compare',exact:true}).first().click();
  await sales.getByRole('button',{name:'Compare',exact:true}).first().click();
  await sales.getByRole('button',{name:'Compare 2 selected'}).click();
  await sales.getByRole('table').waitFor();
  await sales.getByRole('button',{name:'View details'}).first().click();
  await sales.getByRole('heading',{name:'Recorded transaction history'}).waitFor();

  const account=page.locator('#account');
  await account.getByRole('button',{name:'Register',exact:true}).click();
  await account.getByLabel('Email').fill('smoke-'+randomUUID()+'@example.test');
  await account.getByLabel('Password').fill('estateiq local smoke test password');
  await account.getByRole('button',{name:'Create account'}).click();
  await account.getByRole('heading',{name:'Saved markets and sales'}).waitFor();
  await sales.getByRole('button',{name:'Save sale'}).click();
  await account.getByRole('button',{name:/Open saved sale/}).waitFor();
  await account.getByRole('button',{name:'Remove',exact:true}).click();
  await account.getByText('Use Save market or Save sale to bookmark a record.').waitFor();
  await account.getByRole('button',{name:'Sign out'}).click();
  await account.getByText('Signed out.').waitFor();

  await filters.getByLabel('State',{exact:true}).selectOption('IL');
  await filters.getByLabel('Local geography').selectOption('county');
  await filters.getByLabel('Filter by name or ZIP').fill('Cook County');
  await filters.getByLabel('Market',{exact:true}).selectOption({label:'Cook County'});
  await page.getByText(/^Cook County . Typical home value$/).waitFor();
  await estimate.getByLabel('Valuation method').selectOption('historical');
  await estimate.getByText(/Historical one-family estimates are available/).waitFor();
  await estimate.getByLabel('Assessor building area (sq ft)').fill('1368');
  await estimate.getByLabel('Bedrooms').fill('3');
  await estimate.getByLabel('Bathrooms').fill('1');
  await estimate.getByLabel('Lot area (sq ft), optional').fill('3780');
  await estimate.getByLabel('Year built, optional').fill('1942');
  await estimate.getByLabel('Historical valuation date').fill('2019-07-02');
  await estimate.getByLabel('Parcel latitude').fill('41.9442119117404');
  await estimate.getByLabel('Parcel longitude').fill('-87.7759389854741');
  await estimate.getByRole('button',{name:'Check valuation'}).click();
  await estimate.getByRole('heading',{name:/Historical estimated value/}).waitFor();
  await estimate.getByRole('heading',{name:'Comparable historical sales'}).waitFor();
  const download=page.waitForEvent('download');
  await estimate.getByRole('button',{name:'Download PDF'}).click();
  assert.equal((await download).suggestedFilename(),'estateiq-historical-valuation.pdf');

  assert.deepEqual(failures,[]);

  const mobile = await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:1});
  await mobile.route('https://tile.openstreetmap.org/**', route=>route.abort());
  await mobile.goto(base);
  await mobile.getByText('United States · Typical home value',{exact:true}).waitFor();
  assert.ok(await mobile.locator('body').evaluate(node=>node.scrollWidth<=document.documentElement.clientWidth));
  const map=await mobile.locator('.map').first().boundingBox();
  assert.ok(map && map.width<=390);
  console.log('Verified desktop and mobile layouts, real market and sale flows, map polygons, comparison, accounts, historical valuation and PDF, and estimate fallback.');
} finally {
  await browser.close();
}




