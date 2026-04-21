# EduPlatform API — Этап 1

Серверная часть (FastAPI + PostgreSQL) образовательной платформы.
Реализованы: база данных, система ролей (родитель / ученик / учитель / администратор / заместитель / главный администратор), регистрация и авторизация (JWT), профили пользователей, каркас административной панели с тонкой настройкой прав доступа.

## Содержание

- [Архитектура и стек](#архитектура-и-стек)
- [Быстрый старт (локально)](#быстрый-старт-локально)
- [Роли и права](#роли-и-права)
- [API — основные эндпоинты](#api--основные-эндпоинты)
- [Структура проекта](#структура-проекта)
- [Тесты](#тесты)
- [Развёртывание на сервере и привязка домена](#развёртывание-на-сервере-и-привязка-домена)
- [Приёмка Этапа 1](#приёмка-этапа-1)

---

## Архитектура и стек

- **Python 3.12**
- **FastAPI** — асинхронный REST API с автодокументацией (OpenAPI / Swagger)
- **PostgreSQL 16** — основная СУБД
- **SQLAlchemy 2.0 (async)** + **asyncpg** — ORM
- **Alembic** — миграции
- **Pydantic v2** — валидация и сериализация
- **python-jose + passlib (bcrypt)** — JWT и хеширование паролей
- **Docker + docker-compose** — контейнеризация
- **nginx** — реверс-прокси (опционально, для production)
- **pytest** — тесты

---

## Быстрый старт (локально)

### 1. Склонируйте проект и создайте `.env`

```bash
cp .env.example .env
# отредактируйте .env: POSTGRES_PASSWORD, SECRET_KEY, FIRST_SUPERADMIN_*
```

Сгенерируйте надёжный `SECRET_KEY`:

```bash
openssl rand -hex 32
```

### 2. Запустите через Docker Compose

```bash
docker compose up -d --build
```

На первом старте будут:

1. Поднята PostgreSQL и дождётся готовности.
2. Применены миграции Alembic.
3. Создан главный администратор (superadmin) из `.env`.
4. Запущен FastAPI на порту `8000`.

### 3. Проверьте работоспособность

- **Документация API:** http://localhost:8000/api/v1/docs
- **Health-check:** http://localhost:8000/health
- **Логин главного администратора** (по умолчанию):
  - email: `admin@eduplatform.local`
  - пароль: `ChangeMe123!` (**обязательно смените** после первого входа)

### Запуск без Docker (dev)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# поднимите PostgreSQL локально, пропишите в .env host=localhost
alembic upgrade head
uvicorn app.main:app --reload
```

---

## Роли и права

### Базовые роли

| Роль | Значение | Описание |
|---|---|---|
| `student` | ученик | Регистрируется самостоятельно, видит свой профиль и учителей |
| `parent` | родитель | Регистрируется самостоятельно |
| `teacher` | учитель | Регистрируется самостоятельно (в реальном проекте обычно через админа) |
| `admin` | администратор | Создаётся только другим админом, права выдаются вручную |
| `deputy_admin` | заместитель главного | Может управлять обычными администраторами |
| `superadmin` | главный администратор | Все права, в т.ч. управление другими главными администраторами |

### Иерархия прав

- **Superadmin** — неявно имеет все права. Единственный, кто может назначать/смещать других superadmin'ов.
- **Deputy admin** — может создавать/редактировать/удалять пользователей любых ролей, **кроме** superadmin; может выдавать права обычным администраторам.
- **Admin** — ровно те возможности, которые ему выдали (см. список `AdminPermission` ниже). По умолчанию — только `view_users`.

### Список гранулярных прав (`AdminPermission`)

```
view_users             — просмотр списка пользователей
create_users           — создание пользователей
edit_users             — редактирование пользователей
delete_users           — удаление пользователей
assign_roles           — смена ролей у пользователей
manage_admins          — выдача/отзыв прав администраторам
manage_superadmins     — только для superadmin
view_reports           — (на будущие этапы)
manage_classes         — (на будущие этапы)
manage_subjects        — (на будущие этапы)
```

Superadmin или deputy назначают этот набор через `PUT /api/v1/admin/users/{id}/permissions`.

---

## API — основные эндпоинты

Полная интерактивная документация: **`/api/v1/docs`**

### Auth (`/api/v1/auth`)

| Метод | Путь | Описание |
|---|---|---|
| POST | `/register` | Самостоятельная регистрация (только student/parent/teacher) |
| POST | `/login` | Логин по email+паролю, возвращает access+refresh токены |
| POST | `/refresh` | Обновление access-токена по refresh-токену |
| GET | `/me` | Текущий пользователь |

### Users (`/api/v1/users`) — авторизованным

| Метод | Путь | Описание |
|---|---|---|
| GET | `/` | Список пользователей (обычный юзер видит только учителей) |
| GET | `/{user_id}` | Профиль пользователя |

### Profiles (`/api/v1/profiles`)

| Метод | Путь | Описание |
|---|---|---|
| GET | `/me` | Свой профиль |
| PATCH | `/me` | Редактировать свой профиль |
| GET | `/{user_id}` | Чужой профиль (по правилам видимости) |
| PATCH | `/{user_id}` | Только админы — редактировать чужой профиль |

### Admin (`/api/v1/admin`)

| Метод | Путь | Требуемое право | Описание |
|---|---|---|---|
| GET | `/users` | `view_users` | Список пользователей для админа (с фильтрами/поиском/пагинацией) |
| GET | `/users/{id}` | `view_users` | Пользователь + его права |
| POST | `/users` | `create_users` | Создание пользователя любой роли (с учётом иерархии) |
| PATCH | `/users/{id}` | `edit_users` | Редактирование |
| DELETE | `/users/{id}` | `delete_users` | Удаление |
| GET | `/permissions` | любая админ-роль | Список всех возможных прав |
| GET | `/users/{id}/permissions` | `view_users` | Права конкретного пользователя |
| PUT | `/users/{id}/permissions` | `manage_admins` | Заменить набор прав |

### Примеры запросов

**Логин:**
```bash
curl -X POST http://localhost:8000/api/v1/auth/login \
  -d "username=admin@eduplatform.local&password=ChangeMe123!"
```

**Создание учителя:**
```bash
curl -X POST http://localhost:8000/api/v1/admin/users \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "email": "teacher@school.ru",
    "password": "strong_password_1",
    "full_name": "Мария Петрова",
    "role": "teacher",
    "subject": "Математика",
    "phone": "+7-900-000-00-00"
  }'
```

**Выдача прав администратору:**
```bash
curl -X PUT http://localhost:8000/api/v1/admin/users/5/permissions \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"permissions": ["view_users", "create_users", "edit_users"]}'
```

---

## Структура проекта

```
edu_platform/
├── app/
│   ├── main.py                 FastAPI entrypoint
│   ├── core/
│   │   ├── config.py           pydantic-settings, .env
│   │   ├── roles.py            UserRole, AdminPermission
│   │   └── security.py         JWT, bcrypt
│   ├── db/
│   │   ├── session.py          async engine + get_db
│   │   └── init_db.py          bootstrap superadmin
│   ├── models/user.py          User, Profile, AdminPermissionGrant
│   ├── schemas/                Pydantic схемы
│   ├── services/user_service.py  бизнес-логика
│   └── api/
│       ├── deps.py             зависимости (auth, guards)
│       └── routes/             auth, users, profiles, admin
├── alembic/                    миграции
├── tests/                      pytest
├── nginx/                      конфиг реверс-прокси
├── scripts/entrypoint.sh       wait-for-db + migrate + serve
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── README.md
```

---

## Тесты

Тесты используют in-memory SQLite (aiosqlite), DB не требуется.

```bash
pip install -r requirements.txt
pytest -v
```

---

## Развёртывание на сервере и привязка домена

Ниже — пошаговая инструкция для сервера на Ubuntu 22.04/24.04.

### 1. Подготовка сервера

```bash
# SSH на сервер под root или пользователем с sudo
sudo apt update && sudo apt upgrade -y
sudo apt install -y ca-certificates curl gnupg git

# Установка Docker
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
newgrp docker

# Проверка
docker --version
docker compose version
```

### 2. Загрузка проекта

```bash
# вариант А — через git
git clone <your-repo-url> /opt/eduplatform
cd /opt/eduplatform

# вариант Б — через scp (из локальной машины)
# scp edu_platform.zip user@server:/opt/
# ssh user@server "cd /opt && unzip edu_platform.zip"
```

### 3. Настройка `.env`

```bash
cp .env.example .env
nano .env
```

Обязательно:
- `POSTGRES_PASSWORD` — сложный пароль,
- `SECRET_KEY` — `openssl rand -hex 32`,
- `FIRST_SUPERADMIN_EMAIL` + `FIRST_SUPERADMIN_PASSWORD` — реквизиты главного админа,
- `CORS_ORIGINS` — список ваших фронтов (`https://app.example.com`) через запятую.

### 4. Привязка домена

На стороне регистратора / DNS-хостинга создайте **A-запись**, указывающую на IP сервера:

```
A    your-domain.com       → 203.0.113.10
A    www.your-domain.com   → 203.0.113.10
```

После DNS propagation (5–60 минут) проверьте:

```bash
dig +short your-domain.com
```

### 5. Запуск сервисов с nginx

В `nginx/conf.d/default.conf` замените `your-domain.com` на свой домен.

```bash
# Запуск API + БД + nginx
docker compose --profile with-nginx up -d --build
```

Проверка:

```bash
curl http://your-domain.com/health
# {"status":"ok"}
```

### 6. HTTPS через Let's Encrypt

Остановите nginx, выпустите сертификат через `certbot`, положите в `nginx/certs/`:

```bash
# временно остановите контейнер nginx
docker compose stop nginx

# выпуск сертификата (standalone-режим занимает 80 порт)
sudo apt install -y certbot
sudo certbot certonly --standalone -d your-domain.com -d www.your-domain.com

# скопируйте сертификаты в монтируемую директорию
sudo cp /etc/letsencrypt/live/your-domain.com/fullchain.pem nginx/certs/
sudo cp /etc/letsencrypt/live/your-domain.com/privkey.pem   nginx/certs/
sudo chown $USER: nginx/certs/*.pem
```

Раскомментируйте HTTPS-блок и редирект в `nginx/conf.d/default.conf`, затем:

```bash
docker compose --profile with-nginx up -d
```

Автообновление сертификатов:

```bash
sudo crontab -e
# добавьте строку:
0 3 * * * certbot renew --quiet --deploy-hook "cp /etc/letsencrypt/live/your-domain.com/*.pem /opt/eduplatform/nginx/certs/ && docker compose -f /opt/eduplatform/docker-compose.yml restart nginx"
```

### 7. Firewall

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80
sudo ufw allow 443
sudo ufw enable
```

### 8. Обновление сервиса

```bash
cd /opt/eduplatform
git pull        # или замена файлов
docker compose --profile with-nginx up -d --build
```

### 9. Бэкап базы

```bash
docker exec eduplatform_db pg_dump -U eduplatform eduplatform | gzip > backup_$(date +%F).sql.gz
```

---

## Приёмка Этапа 1

Чек-лист соответствия ТЗ:

- [x] **Серверная часть** — FastAPI, REST, OpenAPI-документация.
- [x] **База данных** — PostgreSQL, миграции Alembic.
- [x] **Система ролей** — родитель, ученик, учитель, администратор, заместитель, главный администратор.
- [x] **Регистрация и авторизация** — JWT (access + refresh), bcrypt-хеши.
- [x] **Профили пользователей** — ФИО, контакты (телефон), класс (grade), школа, предмет (subject), аватар, био.
- [x] **Каркас админ-панели** — CRUD пользователей, назначение ролей.
- [x] **Главный администратор может назначать разный доступ** другим администраторам (`PUT /admin/users/{id}/permissions`).
- [x] **Заместитель** может делать то же самое, кроме управления другими superadmin.
- [x] **Развёртывание** — Docker Compose (API + PostgreSQL + nginx), инструкция по привязке домена и SSL.
- [x] **Вход под любой ролью** — `POST /auth/login`.
- [x] **Просмотр профилей** — `GET /profiles/me`, `GET /profiles/{id}`, `GET /users/{id}`.
- [x] **Создание пользователей администратором** — `POST /admin/users`.

### Демо-сценарий для приёмки

1. Открыть `https://your-domain.com/api/v1/docs`.
2. Залогиниться главным администратором.
3. Создать учителя через `POST /admin/users` (указать ФИО, email, предмет).
4. Создать ученика (указать ФИО, email, класс).
5. Создать администратора, выдать ему права `view_users + create_users`.
6. Залогиниться новым администратором → убедиться, что он может создавать пользователей, но не может, например, удалять (`DELETE /admin/users/{id}` → 403).
7. Залогиниться учеником → `GET /profiles/me` показывает его профиль.

---

## Следующие этапы (вне объёма Этапа 1)

- Модули расписания, уроков, заданий, оценок.
- Уведомления (email, push).
- Фронтенд (личные кабинеты по ролям).
- Файловое хранилище.
- Аналитика и отчёты.

---

## Лицензия

Внутренний проект. Все права принадлежат заказчику.
