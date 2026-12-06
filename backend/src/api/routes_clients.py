"""Client management endpoints."""

from typing import List
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from backend.src.api.deps import get_db, get_orchestrator, verify_api_key
from backend.src.models.schemas import ClientCreateRequest, ClientResponse
from backend.src.services.orchestrator import MultiAgentOrchestrator

router = APIRouter(prefix="/api/clients", tags=["Clients"], dependencies=[Depends(verify_api_key)])


@router.post("", response_model=ClientResponse, status_code=status.HTTP_201_CREATED)
def create_client(
    payload: ClientCreateRequest,
    db: Session = Depends(get_db),
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> ClientResponse:
    client = orch.client_agent.register_client(db, payload)
    return ClientResponse.model_validate(client, from_attributes=True)


@router.get("", response_model=List[ClientResponse])
def list_clients(
    db: Session = Depends(get_db),
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> List[ClientResponse]:
    clients = orch.client_agent.list_clients(db)
    return [ClientResponse.model_validate(c, from_attributes=True) for c in clients]


@router.get("/{client_id}", response_model=ClientResponse)
def get_client(
    client_id: str,
    db: Session = Depends(get_db),
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> ClientResponse:
    client = orch.client_agent.get_client(db, client_id)
    return ClientResponse.model_validate(client, from_attributes=True)
