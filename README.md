# Работа Челябинск

Android-приложение с серверным мониторингом вакансий HH.ru и push-уведомлениями Firebase Cloud Messaging.

## Что уже заложено
- Поиск вакансий по Челябинску через официальный API HH.ru.
- Фильтрация по формулировкам о ежедневной оплате, свободном и гибком графике, подработке.
- Удаление дубликатов по ID вакансии.
- Телефон показывается только если источник действительно передал его в контактах вакансии.
- GitHub Actions запускает проверку каждые 15 минут (расписание GitHub может задерживаться).
- Android-клиент подписывается на FCM topic `chelyabinsk-jobs`.

## Важно: однократная настройка Firebase для push и APK
Создайте Firebase project, добавьте Android app с package name `ru.chelyabinsk.jobs`, скачайте `google-services.json` и добавьте его в корень репозитория в папку `app/` (путь `app/google-services.json`). Затем в GitHub: Settings → Secrets and variables → Actions → New repository secret:
- Name: `FCM_SERVICE_ACCOUNT`
- Value: JSON содержимое service-account key Firebase проекта (Project settings → Service accounts → Generate new private key).

Без Firebase файла APK не соберётся, а без service-account secret push не будет отправляться. Никогда не публикуйте эти ключи в репозитории.

## Сборка
Откройте Actions → Scan Chelyabinsk jobs → Run workflow. APK появится в Artifacts после успешной сборки. Первичная сборка требует Firebase config.
