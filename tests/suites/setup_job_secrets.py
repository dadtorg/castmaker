""""""
from dataclasses import replace

from farm.runpod import jobs
from server import routes

def test_a_served_job_result_holds_no_credential(monkeypatch):
    held = jobs.Job(kind="provision", state=jobs.DONE, step="", steps_done=6, steps_total=6, started=0.0)
    held = replace(held, result={"COMFY_URL": "https://pod.example.test", "COMFY_TOKEN": "$2b$12$synthetic",
                                 "volume_id": "vol1", "agent_token": "synthetic", "RUNPOD_API_KEY": "synthetic"})
    monkeypatch.setattr(jobs, "read", lambda kind: held)
    served = routes.read_job("provision")["result"]
    assert served == {"COMFY_URL": "https://pod.example.test", "volume_id": "vol1"}
