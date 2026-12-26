# RiderGuard Mobile Sensor Integration Architecture (Future Android Client)

> **Status:** Extensible backend interface implemented and ready for future client integration. No physical Android hardware app is bundled in this repository.

## 1. Ingestion Options

### Option A — REST Single-Packet Ingestion
- **Endpoint:** `POST /api/live/ingest`
- **Auth:** Optional Bearer JWT (`Authorization: Bearer <token>`) when `AUTH_REQUIRED=true` in backend environment.
- **Use case:** Low-frequency telemetry batches or connectivity testing.

### Option B — Persistent WebSocket Stream
- **Endpoint:** `WS /api/ws/live`
- **Message shape:**
```json
{
  "action": "packet",
  "data": {
    "timestamp": "2026-12-26T17:00:00.000Z",
    "accel_x": 0.04,
    "accel_y": -0.02,
    "accel_z": 0.99,
    "gyro_x": 1.2,
    "gyro_y": -0.8,
    "gyro_z": 2.4,
    "speed": 42.5,
    "gps_lat": 12.9716,
    "gps_lon": 77.5946,
    "gps_source": "device",
    "is_simulated": false,
    "device_id": "android-rider-001"
  }
}
```

## 2. Field Validation Limits
| Field | Unit | Required | Valid Range |
|---|---|---|---|
| `accel_x`, `accel_y`, `accel_z` | `g` | Yes | `[-50.0, 50.0]` |
| `gyro_x`, `gyro_y`, `gyro_z` | `deg/s` | No (default `0`) | `[-2000.0, 2000.0]` |
| `speed` | `km/h` | No | `[0.0, 350.0]` |
| `gps_lat` / `gps_lon` | decimal degrees | No | `[-90, 90]` / `[-180, 180]` |
| `timestamp` | ISO 8601 UTC | Recommended | Server assigns UTC if omitted |
| `gps_source` | string | No | `"device"` or `"simulated"` |
| `is_simulated` | boolean | No | `false` for physical hardware |

## 3. Environment Configuration (Production / Multi-User)
- `AUTH_REQUIRED=true`
- `JWT_SECRET=<strong-random-secret>` *(never hardcode)*
- `CORS_ORIGINS=["https://your-domain.example"]`
- `RATE_LIMIT_REQUESTS_PER_MINUTE=240`
- `UPLOAD_TTL_HOURS=24`
