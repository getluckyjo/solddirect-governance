// Render an HTML file to an A4 PDF with Chromium: node render_pdf.js <abs html> <abs pdf>
const { chromium } = require('playwright');
(async () => {
  const [html, pdf] = process.argv.slice(2);
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto('file://' + html, { waitUntil: 'networkidle' });
  await page.pdf({ path: pdf, format: 'A4', printBackground: true, preferCSSPageSize: true });
  const fits = await page.evaluate(() => document.body.scrollHeight <= 1123 + 4);
  console.log(fits ? 'one page' : 'OVERFLOW');
  await browser.close();
})();
