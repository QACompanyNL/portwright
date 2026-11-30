import { Builder, By, Key } from "selenium-webdriver";

async function run() {
  const driver = await new Builder().forBrowser("chrome").build();
  await driver.get("https://example.com");
  const title = await driver.getTitle();
  const elem = await driver.findElement(By.id("username"));
  await elem.sendKeys("hello");
  await elem.click();
  const allLinks = await driver.findElements(By.css(".link"));
  await driver.switchTo().frame("myframe");
  await driver.manage().addCookie({ name: "a", value: "b" });
  await elem.sendKeys(Key.PAUSE);
  await driver.quit();
}

run();
