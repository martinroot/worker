/**
 * Держит открытым видимое окно Chrome с постоянным профилем.
 * Запускается один раз и висит: вы в нём логинитесь руками, а скрипты
 * подключаются к этому же окну через withAttachedPage.
 *
 *   bun serve.ts [url]
 */
import { withVisiblePage, waitForEnter, shutdown, PROFILE_DIR } from "./browser";

const url = process.argv[2];

await withVisiblePage(async (page) => {
  if (url) await page.goto(url);
  console.log(`Профиль: ${PROFILE_DIR}`);
  console.log("Окно открыто, порт 9222 слушает. Скрипты могут подключаться.");
  await waitForEnter("Enter — закрыть окно и сохранить сессию.");
});

await shutdown();
