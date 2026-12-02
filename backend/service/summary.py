"""课堂总结：把一次会话的尝试、跳过与证据收敛成老师/家长可读的结论。

只接收课程包与会话快照（纯数据），不持有会话状态，也不反向依赖 session 层。
"""

from __future__ import annotations

from typing import Any

from backend.service.course import next_task_id
from backend.tutor.enums import Support, TransferStatus


def build_summary(bundle, snapshot: dict[str, Any]) -> dict[str, Any]:
    """bundle 为 CourseBundle；snapshot 为 SessionStore.session_snapshot() 的返回值。"""
    course = bundle.course
    content_version = bundle.content_version
    order = bundle.task_order()
    titles = {task_id: bundle.tasks[task_id]["title"] for task_id in order}

    attempts_by_task = snapshot.get("attempts") or {}
    history = {
        task_id: [item for item in attempts_by_task.get(task_id, [])
                  if item.get("contentVersion") in (None, content_version)]
        for task_id in order
    }

    completed: list[str] = []
    independent: list[str] = []
    for task_id in order:
        if any(item["outcome"] == "succeeded" for item in history[task_id]):
            completed.append(titles.get(task_id, task_id))
            if any(item["independent"] for item in history[task_id]):
                independent.append(titles.get(task_id, task_id))

    main_id = bundle.entry_task_id
    variant_id = next_task_id(bundle.tasks[main_id])
    variant_completed = any(item["outcome"] == "succeeded" for item in history[variant_id])
    main_completed = any(item["outcome"] == "succeeded" for item in history[main_id])
    transfer_id = bundle.transfer_task_id

    skip_versions = snapshot.get("skipVersions") or {}
    skipped = sorted(
        task_id for task_id in (snapshot.get("skipped") or [])
        if skip_versions.get(task_id) in (None, content_version)
    )
    current_run_ids = {record["requestId"] for attempts in history.values() for record in attempts}
    observation = next(
        (item["observedFact"] for item in reversed(snapshot.get("evidence") or [])
         if item.get("sourceType") == "edit_trace" and item.get("requestId") in current_run_ids),
        None,
    )

    to_verify: list[str] = []
    transfer = _transfer_summary(transfer_id, history[transfer_id], skipped) if transfer_id else None
    if transfer and transfer["support"] != Support.NONE:
        to_verify.append(f"下次可以试着独立完成「{titles[transfer_id]}」。")
    elif not transfer and not variant_completed:
        to_verify.append("还没在新任务里独立练习这节课的内容")
    to_verify.append("这次只观察了当前会话，长期表现还需要以后再看")

    missing: list[str] = []
    if not any(history.values()):
        missing.append("这次还没有运行记录")
    if skipped:
        missing.append("有任务被暂时跳过，可以稍后回来")
    if not main_completed:
        missing.append("初始任务还没完成")

    current = main_id
    recommended_id = None
    while current is not None:
        if current not in bundle.blocked and not any(item["outcome"] == "succeeded" for item in history[current]):
            recommended_id = current
            break
        current = next_task_id(bundle.tasks[current])
    next_step = f"去试试：{titles[recommended_id]}" if recommended_id else "可以再练一道题，比较两次的结果。"

    data: dict[str, Any] = {
        "concepts": list(course["learningObjectives"]),
        "completedTasks": completed,
        "independentThings": independent,
        "toVerify": to_verify,
        "nextStep": next_step,
        "missing": missing,
        "skippedTasks": [titles.get(item, item) for item in skipped],
        "variantAvailable": variant_id in bundle.tasks and not bundle.blocked.get(variant_id),
        "mainCompleted": main_completed,
        "variantCompleted": variant_completed,
        "note": "仅代表本次会话观察，不代表长期能力结论。",
        "taskCount": len(bundle.tasks),
        "nextTaskId": recommended_id,
    }
    if transfer:
        data["transfer"] = {**transfer, "title": titles[transfer_id]}
        transfer_history = history[transfer_id]
        selected_index = next((i for i, record in enumerate(transfer_history)
                               if record["requestId"] == transfer["runRequestId"]), 0)
        if transfer["support"] == Support.NONE and any(
            record["support"] == Support.ASSISTED for record in transfer_history[:selected_index]
        ):
            previous_help = "这道题的较早一次尝试看过提示，选中的完成记录来自后来一次练习。"
            observation = f"{observation or ''}{previous_help}"
        if observation:
            data["observation"] = observation
    return data


def _transfer_summary(task_id: str, attempts: list[dict[str, Any]], skipped: list[str]) -> dict[str, Any]:
    successes = [record for record in reversed(attempts) if record["outcome"] == "succeeded"]
    result = next((record for record in successes if record["support"] == Support.NONE), None)
    if result is None:
        result = next((record for record in successes if record["support"] == Support.ASSISTED), None)
    if result is None and successes:
        result = successes[0]
    if result:
        status = TransferStatus.COMPLETED.value
    elif task_id in skipped:
        status = TransferStatus.SKIPPED.value
    elif attempts:
        status = TransferStatus.IN_PROGRESS.value
    else:
        status = TransferStatus.NOT_STARTED.value
    return {
        "taskId": task_id, "status": status, "support": (result or {}).get("support") or Support.UNKNOWN,
        "runRequestId": result["requestId"] if result else None,
    }
