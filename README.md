# Orbit Server 🪐

The backend API and websocket server for **Orbit**, an anonymous feedback board system.

## ✨ Features

- **Ghost Identity System**: Zero-login authentication using persistent, hashed "Ghost IDs".
- **Real-Time WebSockets**: Powered by FastAPI native WebSocket support for live board updates.
- **Board Management**: Secure creation, claiming, and administration of feedback boards.
- **Permissions System**: Granular permission logic for Authors, Admins, and Guests.
- **Stripe Integration**: Secure payment processing and webhook handling for Orbit Pro.
- **Freemium Lifecycle**: Server-side enforcement of board limits and automated data retention/purging policies.
- **Background Tasks**: Celery workers for housekeeping and async processing.

## 🏗 System Architecture

Orbit uses a **Real-Time Event Bus** architecture:

1.  **API Layer**: FastAPI handles board configuration and persistent storage (PostgreSQL).
2.  **Websocket Layer**: FastAPI native WebSocket manages long-lived connections.
3.  **State Broker**: Redis acts as the Celery broker, broadcasting note movements and edits to all connected peers in a "Board Group".
4.  **Worker Layer**: Celery handles asynchronous tasks like data purging and payment reconciliation.

## 🛠 Tech Stack

- **Framework**: [FastAPI](https://fastapi.tiangolo.com/) + [SQLAlchemy 2.0](https://www.sqlalchemy.org/)
- **Real-Time**: FastAPI WebSocket
- **Asynchronous**: [Celery](https://docs.celeryq.dev/) + [Redis](https://redis.io/)
- **Database**: PostgreSQL
- **Migrations**: [Alembic](https://alembic.sqlalchemy.org/)
- **Security**: python-jose (JWT), CORS Headers
- **Testing**: [Pytest](https://pytest.org/)

## 🚀 Getting Started

### Prerequisites

- Python 3.11+
- PostgreSQL
- Redis

### 🔐 Environment Variables

Create a `.env` file in the root directory:

```env
DEBUG=True
SECRET_KEY=your_secret_key
DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/orbit
REDIS_URL=redis://localhost:6379/1
STRIPE_SECRET_KEY=sk_test_...
STRIPE_WEBHOOK_SECRET=whsec_...
ALLOWED_HOSTS=localhost,127.0.0.1
CORS_ALLOWED_ORIGINS=http://localhost:3000
```

### Installation

1.  Clone the repository:

    ```bash
    git clone https://github.com/GreyyDaze/orbit-fast-api.git
    cd orbit-fast-api
    ```

2.  Create and activate virtual environment:

    ```bash
    python3 -m venv venv
    source venv/bin/activate
    ```

3.  Install dependencies:

    ```bash
    pip install -r requirements.txt
    ```

4.  **Start Infrastructure (Postgres & Redis)**:

    ```bash
    docker-compose up -d
    ```

5.  Run the Server:

    ```bash
    uvicorn app.main:app --reload
    ```

6.  Start Celery (for background tasks):

    ```bash
    # Worker
    celery -A app.tasks.celery worker -l info

    # Beat (Scheduler)
    celery -A app.tasks.celery beat -l info
    ```

## 🗺 Project Structure

```text
├── app/
│   ├── api/v1/          # API routes (identity, workspace, payments, ws)
│   ├── models/          # SQLAlchemy models
│   ├── schemas/         # Pydantic request/response schemas
│   ├── services/        # Business logic (auth, etc.)
│   ├── tasks/           # Celery tasks (data purge)
│   └── websocket/       # WebSocket connection manager
├── alembic/             # Database migrations
└── requirements.txt     # Project dependencies
```

## 🧪 Testing

```bash
pytest
```

## Performance Testing (k6)

The project includes a [k6](https://k6.io/) script to benchmark WebSocket performance with latency measurement.

**Thresholds enforced:**
- p95 message latency < 50ms
- Average max VU latency < 100ms
- Message success rate > 99%
- Connection success rate > 95%

**Run Test:**
```bash
BOARD_ID="your-uuid-here" k6 run scripts/load_test.js
```
