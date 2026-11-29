# Сертификаты НУЦ Минцифры

API MAX (`platform-api2.max.ru`) и GigaChat используют сертификаты
Национального удостоверяющего центра Минцифры. Чтобы Python им доверял,
положите в эту папку два файла с https://www.gosuslugi.ru/crt:

- `Russian_Trusted_Root_CA.cer` — корневой сертификат;
- `Russian_Trusted_Sub_CA.cer` — выпускающий сертификат.

Подойдут и варианты `russian_trusted_*_pem.crt` из раздела для Linux:
код читает файлы `.crt`, `.cer`, `.pem` в форматах PEM и DER.

Это публичные сертификаты, их можно хранить в репозитории.
Системно ничего устанавливать не нужно: код подключает их сам
(см. `newsbot/max_client.py`, функция `build_ssl_context`).
