# Айдентика Rage VPN

Исходный каталог `Rage: bot/assets/` на коммите `649fea4`. Перенос файлов относится к этапу 4. Здесь зафиксированы назначения, а ниже — точные отпечатки оригиналов и индекс custom emoji.

| Элемент | Где появляется | Механизм Bedolaga и проверка |
|---|---|---|
| rage-start.mp4 | onboarding.py:handle_onboarding, /start и приветствие нового клиента | start_media_service, ключ BOT_START_VIDEO_FILE_ID; у отсутствующего/недействительного file_id нужен текстовый или фото-вариант. |
| rage-cabinet.png, rage-connect.png | account.py:handle_account → dashboard; onboarding.py и handlers.py → тест, устройство, tester и бесплатные дни | Штатная отправка меню с медиа, подпись и клавиатура. Для индивидуальных обложек проверить поддержку на каждом экранном обработчике. |
| rage-renew.png, rage-referral.png | RenewalFlow.open при подписи ≤1024, ref:cancel/clear и реферальный профиль | При смене формы редактируется caption или text в зависимости от отправленного сообщения. Лимит подписи проверять после подстановки переменных. |
| rage-banner.png | Старый Node-вход bot/main.mjs загружает общий баннер | Сохранить исходник как резервный логотип после согласования. Действующий Python-вход показывает специализированные обложки. |
| rage-ios-happ.mp4, rage-ios-incy.mp4, rage-ios-karing.mp4 | onboarding.handle_connection ищет rage-{platform}-{client}.mp4, затем файл из OnboardingConfig.videos; при отказе отправляет шаги без пометы о видео | Привязка по паре платформа/клиент. Для других комбинаций использовать текстовый сценарий, пока владелец не предоставит файл либо проверяемый file_id. |
| marketing/access-suspended.png, comeback.png, discount-expiring.png, hours-left.png, sub-expiring.png | Темы остановки доступа, возврата, окончания скидки, последних часов и истечения. background.Background.marketing выбирает item.photo при длине ≤1024 и возвращается к тексту при ошибке | Шаблоны уведомлений и медиа рассылок. В e2e/marketing-defaults.json photos пуст, в marketing_config.settings.photos на срезе 0 ключей. Имя картинки само по себе не доказывает её отправку конкретной цепочкой. |
| admin/public/logo.png, e2e/import/logo.png, admin/public/emoji/*.webp | Шапка старого web UI, бренд страницы импорта и 27 локальных предпросмотров иконок | Использовать логотип в соответствующем целевом контексте с учётом подтверждённых владельцем прав. WebP — графика для превью. Для inline-кнопки Telegram используется numeric custom_emoji_id. |
| QR реферала, copied URL, inline article | referrals.py, handlers.Handler.inline, telegram.py формируют QR по проверенной ссылке и кнопку передачи приглашения | Динамические QR и ссылки только для текущего владельца. Тестовые изображения генерировать с фиктивными ссылками. |
| Страницы клиента и правовые тексты | e2e/import/{index.html,style.css,app.mjs}, e2e/dashboard/{rage.css,style.css}, e2e/legal/{terms.html,privacy.html,style.css} | Сохранить адреса, назначение и визуальные материалы для целевых пользовательских сценариев. Правовые тексты и описание сбора данных должны отражать фактическое поведение новой системы. |

### Текст, эмодзи и кнопки

`screens.py` задаёт заголовки «⚡ RAGE VPN», «Профиль», «Ваша подписка», «Информация о тарифе», «Срок действия», тексты guide/install, cabinet, payment и referral. Деньги — ₽, копейки через запятую, тысячи через пробел. Даты — русские месяцы, время Europe/Moscow, бессрочный доступ имеет отдельную подпись. Пользовательские строки экранируются, для профиля используются b, blockquote, code, для исходной цены — s. `background.py` содержит чек и успешное соединение; `renewal.py:promo_error` — причины отказа. Тон приветствия и офферов допускает «ты», ряд инструкций обращается на «вы». Переносить строками, не выравнивая тон автоматически.

`telegram.py:LABELS, HEADINGS, decorate` задают пары обычная иконка/заголовок и меняют только совпадающие кнопки/элементы text или caption. Базовые символы включают 👨‍💻 👤 🆔 👥 💳 🌐 📋 💎 📱 ✅ 🔄 🎟 💬 📲 🗑 🛒 ◀️ ⚡ 🎁. Полный текст и пунктуация — в screens.py и перечисленных обработчиках. `screens.b/back/link` хранят ряды, url/callback, primary/success для выбранного периода и оплаты. Для копирования используется CopyTextButton; приглашения используют switch inline. При ошибке прав на custom emoji Telegram-адаптер предусматривает повтор без оформления. Карта действий и ветвей — [SCREEN_MAPPING](SCREEN_MAPPING.md).

В Bedolaga использовать [локализацию ru](../../app/localization/locales/ru.json), [исходный набор ru.yml](../../app/localization/default_locales/ru.yml), [меню](../../app/services/menu_layout/service.py), [inline-клавиатуры](../../app/keyboards/inline.py) и start_media_service. Предпросмотр включает plain text, HTML, подпись к фото/видео, узкое мобильное окно и клавиатуру с обычными эмодзи. Проверить fallback отдельно от отрисовки custom emoji.

### Происхождение и условия отправки

`telegram_media_cache(bot_id,content_hash,file_id)` содержит 40 разных хешей и 40 file_id для одного бота. Значения file_id и содержимое сообщений в отчёт не включены. В продакшене их применимость зависит от идентичности бота. Для изолированного теста использовать моки, собственные медиа и тестовые разрешения. Владелец подтвердил принадлежность айдентики Rage. Права самого Telegram-бота на отправку медиа и emoji проверяются на стенде. Медиавложения старых рассылок могут храниться в файловом томе вне дампа; наличие строки broadcasts.media не гарантирует наличие оригинала.

Список маркетинговых строк, условий и кнопок — `Rage: e2e/marketing-defaults.json:steps`, `marketing-policy.mjs`, `marketing-offers.mjs`: начало/подключение, trial, sub, возврат, invoice, paid, idle. Применённые оператором шаблоны могли отличаться от исходных. В закрытой среде сверять конфигурацию по структуре и хешу без публикации пользовательских сообщений или промокодов.

### Исходные файлы

| Путь в Rage | Размер, байт | Геометрия | SHA-256 |
|---|---:|---|---|
| `bot/assets/marketing/access-suspended.png` | 153358 | 1280×720 | `e6c3a55f41f1b962955e4822b37c68b36189b56bd88d3166b3996ce2f664638e` |
| `bot/assets/marketing/comeback.png` | 155243 | 1280×720 | `50b18898e7706efaef909a5b241f0956f6a1af31f368115ab4ca146a401df6a2` |
| `bot/assets/marketing/discount-expiring.png` | 146964 | 1280×720 | `e4013065d7c2161eeed043222cd6a476e2f7312ca29588621a54e4102760a549` |
| `bot/assets/marketing/hours-left.png` | 157965 | 1280×720 | `fcedb0066a9363f5f94c4d24103dd9117a7bea36fa7c690728d72ebde44f91b0` |
| `bot/assets/marketing/sub-expiring.png` | 159402 | 1280×720 | `6cfe549cb29daf412dcd040b3d71fddc2cd3315546dde1b82a1a6013101ac4d1` |
| `bot/assets/rage-banner.png` | 1859674 | 1536×1024 | `696d0b8839ea95c557174c27e051c0579a9b4ab92b72acc227525076c079ad56` |
| `bot/assets/rage-cabinet.png` | 1191228 | 1280×720 | `28ae480831f07c0ac3d09e954d3e816f12b8b59fe716e1c83f82e69d10f46f1a` |
| `bot/assets/rage-connect.png` | 1195775 | 1280×720 | `e6c9f69510a2380ec8d97b27713c09565fb3952d11c2e2f3d6b0eb8f7bf22710` |
| `bot/assets/rage-ios-happ.mp4` | 1489549 | 720×1280 | `dd187541510f7e4be62ccf57475eeb944cdce5e2de2a9addba834410594d498c` |
| `bot/assets/rage-ios-incy.mp4` | 2494418 | 720×1280 | `8617b68eb85e4b62231d02c356e364056a3f089569fb27e9878268f959cc26ba` |
| `bot/assets/rage-ios-karing.mp4` | 6364134 | 464×848 | `09a243738717debe437dab7d506a5053a0598adad3c310b3c547426cde3739ff` |
| `bot/assets/rage-menu-icons.json` | 1085 | — | `1a5a1da86e9f8ffdc0143f1368de269574df8ff02a164a4d103e29d17b0e085a` |
| `bot/assets/rage-referral.png` | 1196185 | 1280×720 | `3f48adf629936c4593dba254cb2014909aefe77f2333b81e76bfec129951fc5a` |
| `bot/assets/rage-renew.png` | 1191437 | 1280×720 | `e9482c9ebf280e6418aed61d157d4796c975dc5df9ac44c106b59a82fbb040c9` |
| `bot/assets/rage-start.mp4` | 239875 | 1998×1080 | `9813f2195107be5f9322bc16e482fe3863c1bd4ba26c63b775f4f8f9df416763` |
| `admin/public/logo.png` | 82878 | 4000×874 | `7f7ee6b523cccbecca3f6ad6d449a920de3924005f45afb4c7d58da82e1e7bbd` |
| `e2e/import/logo.png` | 82878 | 4000×874 | `7f7ee6b523cccbecca3f6ad6d449a920de3924005f45afb4c7d58da82e1e7bbd` |

### Набор Telegram

Имя набора в исходнике — `rage_glass_complete_v2_by_Ragevpnprobot`. Для каждого ключа существует одноимённый предпросмотр в `admin/public/emoji/<ключ>.webp`. Ключи install, connect_header и другие резервные элементы проверять по фактическому вызову decorate.

| Ключ | custom_emoji_id |
|---|---|
| renew | `5323440589901968089` |
| devices | `5325608672213116211` |
| promo | `5325985044492231773` |
| referral | `5325650891741635002` |
| support | `5326026082904745055` |
| about | `5325935570763950197` |
| profile | `5325612859806228231` |
| name | `5325793566260243197` |
| id | `5325650513784514242` |
| referrals | `5325973950591706348` |
| balance | `5325631066172598214` |
| subscription | `5325538299173969279` |
| tariff_info | `5323747826092518582` |
| tariff | `5326045603531106707` |
| phone | `5326069389059987616` |
| active | `5325931713883317807` |
| expiry | `5326027483064083711` |
| connect | `5323539408509511832` |
| delete | `5323457602267427708` |
| buy | `5323294719927696232` |
| back | `5325526750006912017` |
| connect_header | `5325729455283416141` |
| ios | `5323295179489193511` |
| android | `5325952175107513308` |
| windows | `5323410795713833160` |
| macos | `5325888244519313890` |
| install | `5325757505714825379` |
