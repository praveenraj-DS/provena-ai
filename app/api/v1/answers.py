"""Questions the documents could not answer, and the answers people typed themselves."""

from fastapi import APIRouter, status

from app.api.deps import AdminKey, Answering, Owner
from app.schemas.assistant import Answers, QuickAnswer, QuickAnswerInput

router = APIRouter(prefix="/answers", tags=["answers"], dependencies=[AdminKey])


@router.get("")
async def list_answers(owner: Owner, service: Answering) -> Answers:
    return await service.list(owner)


@router.post("", status_code=status.HTTP_201_CREATED)
async def add_answer(body: QuickAnswerInput, owner: Owner, service: Answering) -> QuickAnswer:
    return await service.create(owner, body)


@router.put("/{answer_id}")
async def change_answer(answer_id: str, body: QuickAnswerInput, owner: Owner,
                        service: Answering) -> QuickAnswer:
    return await service.update(owner, answer_id, body)


@router.delete("/{answer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_answer(answer_id: str, owner: Owner, service: Answering) -> None:
    await service.delete(owner, answer_id)


@router.delete("/missing/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
async def dismiss_question(question_id: str, owner: Owner, service: Answering) -> None:
    await service.dismiss(owner, question_id)
