# Backend Architecture 🪐

Orbit's backend is a high-concurrency real-time engine designed for anonymity and tactile interaction.

## 1. Overview & Core Principles

- **REST-first write model**: All state changes happen via standard HTTP API calls for robust validation and permission checks.
- **Signal-Driven Broadcast**: Real-time updates are reactive. The database remains the true state, and WebSockets only announce changes.
- **Stateless Identity**: The "Ghost ID" system allows participation without traditional sessions or cookies.

---

## 2. System Design

```mermaid
graph TD
    Client[Browser Client] -->|HTTP PATCH/POST| API[FastAPI]
    API -->|Save| DB[(PostgreSQL)]
    API -->|Broadcast| WS[FastAPI WebSocket]
    WS -->|Real-time Update| AllClients[All Connected Clients]

    subgraph Celery Infrastructure
        Beat[Celery Beat] -->|Schedule| Purge[Purge Task]
        Purge -->|Soft Delete| DB
    end
```

---

## 3. Data Architecture (Database Schema)

### 3.1 `identity.AnonymousProfile`

The anchor for all user interactions.

- `ghost_id`: UUID (Primary Key) - Unique identifier generated on the client.
- `user`: ForeignKey(User, null=True) - Links to a registered account if claimed.
- `is_pro`: Boolean - Flag for premium status.
- `created_at`: Datetime - Used for the 30-day auto-purge policy.

### 3.2 `workspace.Board`

The container for feedback sessions.

- `id`: UUID (Primary Key).
- `creator_ghost`: ForeignKey(AnonymousProfile).
- `title`: String.
- `is_public`: Boolean.
- `secret_admin_token`: UUID - "Master Key" stored in client's LocalStorage for admin actions.

### 3.3 `workspace.Note`

Individual feedback items on the canvas.

- `board`: ForeignKey(Board).
- `creator_ghost`: ForeignKey(AnonymousProfile).
- `content`: Text.
- `color`: ChoiceField (Custom Palette).
- `position_x / position_y`: Float - Global coordinates relative to canvas origin (0,0).
- `upvotes_count`: Integer (Denormalized for performance).

---

## 4. Real-time Infrastructure (Messaging)

Each broadcast event follows a strict JSON structure to ensure the frontend can update its cache without re-fetching.

**Example: `NOTE_MOVED` Event**

```json
{
  "type": "note_moved",
  "payload": {
    "id": "uuid-1234",
    "position_x": 150.5,
    "position_y": -42.0,
    "last_updated_by": "ghost-abcd"
  }
}
```

---

## 5. Logic & Physics (The Gravity Engine)

Popularity is not just a number in Orbit; it's a physical force. When an upvote occurs, the backend calculates the vector between (position_x, position_y) and (0, 0), moving the note 5% closer to the origin. This ensures valuable feedback "clusters" in the center of the workspace naturally.

---

## 6. Engineering Reflections

### Why FastAPI?

We chose FastAPI for its native async support, automatic OpenAPI documentation, and first-class WebSocket handling — enabling sub-10ms broadcast latency without the overhead of a separate Channels layer.
