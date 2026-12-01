"""Authenticated API routes for findings, investigations, simulations and action review."""
from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from marginguard.api.errors import AuthorizationError, RequestError
from marginguard.financial.profitability import PeriodCompleteness, ProfitabilityService
from marginguard.ingestion.errors import RepositoryError
from marginguard.intelligence.actions import ActionCentre, ActionError
from marginguard.intelligence.detection import DetectionError, MarginDeteriorationDetector
from marginguard.intelligence.investigation import (
    InvestigationContext,
    InvestigationError,
    ReadOnlyInvestigationTools,
    StrandsMarginInvestigator,
)
from marginguard.intelligence.simulator import MarginRecoverySimulator, RecoveryScenario


def _response(status: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {"statusCode":status,"headers":{"content-type":"application/json; charset=utf-8","cache-control":"no-store","x-content-type-options":"nosniff"},"body":json.dumps(payload,separators=(",",":"),ensure_ascii=False)}


def _body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded") or not isinstance(raw,str) or len(raw.encode("utf-8")) > 65536:
        raise RequestError("request body must be unencoded JSON up to 64 KB")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RequestError("request body must be valid JSON") from exc
    if not isinstance(value,dict):
        raise RequestError("request body must be a JSON object")
    return value


def _role(resolver: Any, actor: str, tenant: str, allowed: set[str]) -> None:
    role = resolver.role_for(actor,tenant)
    if role not in allowed:
        raise AuthorizationError("the active tenant role cannot perform this operation")


def _completeness(body: dict[str, Any]) -> PeriodCompleteness:
    value = body.get("completeness")
    if not isinstance(value,dict) or set(value) != {"revenue","cloud_cost","labour","other_direct_cost"}:
        raise RequestError("explicit completeness flags for revenue, cloud_cost, labour and other_direct_cost are required")
    if any(not isinstance(v,bool) for v in value.values()):
        raise RequestError("completeness flags must be booleans")
    return PeriodCompleteness(**value)


def handle_intelligence_route(event: dict[str, Any], *, tenant_id: str, actor_sub: str, table: Any, resolver: Any) -> dict[str, Any] | None:
    route = event.get("rawPath") or (event.get("requestContext",{}).get("http",{}).get("path")) or ""
    method = (event.get("requestContext",{}).get("http",{}).get("method") or event.get("httpMethod") or "").upper()
    params = event.get("pathParameters") or {}
    customer_id, period, action_id = params.get("customerId"), params.get("period"), params.get("actionId")
    if route != "/v1/customers" and not route.startswith("/v1/customers/") and not route.startswith("/v1/recommendations"):
        return None
    from marginguard.ingestion import DynamoDbRepository
    repository = DynamoDbRepository(table)
    now = datetime.now(UTC).isoformat().replace("+00:00","Z")
    try:
        if method == "GET" and route == "/v1/customers":
            _role(resolver, actor_sub, tenant_id, {"tenant_admin", "operator", "viewer"})
            customers = repository.list(tenant_id, "customer")
            safe = [{
                "id": row.get("id"),
                "customer_code": row.get("customer_code"),
                "display_name": row.get("display_name") or row.get("legal_name") or row.get("customer_code") or row.get("id"),
                "status": row.get("status", "unknown"),
                "billing_currency": row.get("billing_currency"),
                "timezone": row.get("timezone"),
            } for row in customers]
            safe.sort(key=lambda row: (row.get("display_name") or "").casefold())
            return _response(200, {"customers": safe, "total": len(safe)})

        if method == "GET" and "/findings/" in route and customer_id:
            _role(resolver, actor_sub, tenant_id, {"tenant_admin", "operator", "viewer"})
            rows = repository.list(tenant_id, "finding")
            findings = [row for row in rows if row.get("customer_id") == customer_id and row.get("period") == period]
            findings.sort(key=lambda row: (row.get("severity", ""), row.get("created_at", "")))
            return _response(200, {"customer_id": customer_id, "period": period, "findings": findings, "total": len(findings)})

        if method == "POST" and "/findings/" in route and customer_id:
            _role(resolver,actor_sub,tenant_id,{"tenant_admin","operator"})
            findings = MarginDeteriorationDetector(repository).detect(tenant_id=tenant_id,customer_id=customer_id,period=period)
            inserted = 0
            for finding in findings:
                if repository.get(tenant_id,"finding",finding.finding_id) is None:
                    repository.put_many_atomic(tenant_id,[{"_entity_type":"finding",**finding.to_record(created_at=now)}])
                    inserted += 1
            return _response(200,{"customer_id":customer_id,"period":period,"findings":[finding.__dict__ for finding in findings],"inserted":inserted,"total":len(findings)})
        if method == "POST" and "/investigations/" in route and customer_id:
            _role(resolver,actor_sub,tenant_id,{"tenant_admin","operator"})
            body = _body(event)
            complete = _completeness(body)
            context = InvestigationContext(tenant_id,customer_id,period,actor_sub)
            toolset = ReadOnlyInvestigationTools(repository,ProfitabilityService(repository),context,complete)
            investigator = StrandsMarginInvestigator(model_id=os.environ.get("BEDROCK_MODEL_ID",""),region_name=os.environ.get("BEDROCK_REGION",os.environ.get("AWS_REGION","")),max_tokens=int(os.environ.get("AGENT_MAX_TOKENS","1800")))
            result = investigator.investigate(toolset)
            investigation_id = str(uuid.uuid4())
            record = {"_entity_type":"investigation","schema_version":"1.0","id":investigation_id,"tenant_id":tenant_id,"customer_id":customer_id,"period":period,"actor_sub":actor_sub,"result":result,"tool_calls":toolset.calls,"evidence_ids":sorted(toolset.evidence_ids),"created_at":now,"source":{"system":"margin_guard_investigation","record_id":investigation_id}}
            repository.put_many_atomic(tenant_id,[record])
            return _response(200,{"investigation_id":investigation_id,**result})
        if method == "POST" and "/simulations/" in route and customer_id:
            _role(resolver,actor_sub,tenant_id,{"tenant_admin","operator"})
            body = _body(event)
            complete = _completeness(body)
            base = ProfitabilityService(repository).calculate(tenant_id=tenant_id,customer_id=customer_id,period=period,completeness=complete)
            if base.completeness.value != "COMPLETE":
                return _response(409,{"error":{"code":"incomplete_baseline","missing":list(base.missing),"message":"Simulation requires a complete financial baseline; missing values are not zero."}})
            if any(v is None for v in [base.revenue,base.cloud_cost,base.labour_cost,base.other_direct_cost]):
                raise RequestError("complete financial components are required")
            scenario_body = body.get("scenario")
            allowed = {"cloud_cost_reduction_pct","labour_hours_reduction_pct","contract_repricing","service_tier_revenue_delta","shared_cost_reallocation_delta"}
            if not isinstance(scenario_body,dict) or set(scenario_body)-allowed:
                raise RequestError("scenario contains unsupported fields")
            try:
                scenario = RecoveryScenario(**{key:Decimal(str(value)) for key,value in scenario_body.items()})
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise RequestError("scenario values must be valid decimal numbers") from exc
            result = MarginRecoverySimulator().simulate(currency=base.currency,revenue=base.revenue,cloud_cost=base.cloud_cost,labour_cost=base.labour_cost,other_direct_cost=base.other_direct_cost,scenario=scenario)
            return _response(200,{"customer_id":customer_id,"period":period,"source_fingerprint":base.input_fingerprint,"simulation":result.__dict__})
        if method == "POST" and route == "/v1/recommendations":
            _role(resolver,actor_sub,tenant_id,{"tenant_admin","operator"})
            body = _body(event)
            allowed = {"customer_id","period","title","description","evidence_ids","estimated_impact","confidence","limitations","owner"}
            if set(body)-allowed:
                raise RequestError("recommendation contains unsupported fields")
            action = ActionCentre(repository).create(tenant_id=tenant_id,actor_sub=actor_sub,**body)
            return _response(201,action)
        if method == "POST" and route.endswith("/decision") and action_id:
            _role(resolver,actor_sub,tenant_id,{"tenant_admin","operator"})
            body = _body(event)
            if set(body) != {"decision","reason"}:
                raise RequestError("decision and reason are required")
            result = ActionCentre(repository).decide(tenant_id=tenant_id,action_id=action_id,decision=body["decision"],reason=body["reason"],actor_sub=actor_sub)
            return _response(200,result)
        if method == "GET" and route.endswith("/audit") and action_id:
            _role(resolver,actor_sub,tenant_id,{"tenant_admin","operator","viewer"})
            action = repository.get(tenant_id,"recommendation",action_id)
            if action is None:
                return _response(404,{"error":{"code":"recommendation_not_found","message":"recommendation does not exist in this tenant"}})
            history = [row for row in repository.list(tenant_id,"audit_event") if row.get("action_id") == action_id]
            decisions = [row for row in repository.list(tenant_id,"recommendation_decision") if row.get("action_id") == action_id]
            return _response(200,{"action_id":action_id,"audit_events":sorted(history,key=lambda row:row["created_at"]),
                "decisions":sorted(decisions,key=lambda row:row["created_at"])})
        if method == "GET" and route == "/v1/recommendations":
            _role(resolver,actor_sub,tenant_id,{"tenant_admin","operator","viewer"})
            decisions = {row["action_id"]:row for row in repository.list(tenant_id,"recommendation_decision")}
            actions = []
            for row in repository.list(tenant_id,"recommendation"):
                row["status"] = decisions.get(row["id"],{}).get("decision","PENDING")
                actions.append(row)
            return _response(200,{"recommendations":actions})
    except (RequestError,AuthorizationError,ActionError,DetectionError,InvestigationError,ValueError,TypeError) as exc:
        status = 403 if isinstance(exc,AuthorizationError) else 400
        return _response(status,{"error":{"code":"invalid_intelligence_request","message":str(exc)}})
    except RepositoryError:
        return _response(503,{"error":{"code":"intelligence_persistence_unavailable","message":"intelligence data could not be persisted"}})
    return None
