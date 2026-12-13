from fastapi import Depends

from ..config import (
    LABELS,
    PARAMETERS,
    WORKFLOWS,
    available_goals,
    defaults,
    saved_config,
    validate_config,
)
from ..store import encode


def register(app, store, service, admin):
    from ..priority_inputs import register_inputs

    register_inputs(app, service, admin)

    @app.get("/api/config")
    def get_config(current=Depends(admin)):
        with store.connection() as conn:
            result = {}
            for workflow in WORKFLOWS:
                result[workflow] = {
                    **saved_config(conn, workflow),
                    "defaults": defaults(workflow),
                    "available": available_goals(workflow),
                    "limits": PARAMETERS[workflow],
                }
            return {"workflows": result, "labels": LABELS}

    @app.put("/api/config/{workflow}")
    def save_config(workflow: str, payload: dict, current=Depends(admin)):
        validated = validate_config(workflow, payload)
        with store.connection(write=True) as conn:
            conn.execute(
                "INSERT INTO settings VALUES(?,?) ON CONFLICT(workflow) DO UPDATE SET payload_json=excluded.payload_json",
                (workflow, encode(validated)),
            )
            store.event(conn, current["username"], "Lưu cấu hình", detail=workflow)
        return {"ok": True}
