from contracts.study import Feedback
from ..errors import ApiFailure
from .activities import command, save
from .editions import content, edition


async def submit(access, body, key):
    course = await edition(access,body.exercise.version)
    ident,checksum,existing = await command(access,'exercise',key,body)
    if existing:
        return Feedback.model_validate(existing.payload['response'])
    for lesson in content(course).lessons:
        for exercise in lesson.exercises:
            if exercise.id != body.exercise.id:
                continue
            if exercise.kind == 'choice' and body.answer not in exercise.choices:
                raise ApiFailure('VALIDATION_ERROR',422,'请提交题目列出的选项。')
            if exercise.kind == 'argument':
                result = 'self_review'
                guide = lesson.guides[exercise.point_id]
                terms = [word for word in guide.aliases if word in body.answer]
                observations = [
                    '原答提到“'+terms[0]+'”，可继续标出对应材料。' if terms else '请圈出原答中要查证的人、行为或时间点。',
                    '请核对原答中的条件或因果说明。' if any(t in body.answer for t in ('如果','因为','因此','由于','可能','若'))
                    else '可用“若……则……”补写事实与解释的联系。',
                ]
                criteria = [item+'：'+observations[min(i,1)] for i,item in enumerate(exercise.criteria)]
                feedback = '已记录论证，请逐项自评。' + exercise.rationale
            else:
                correct = body.answer == exercise.reference
                result = 'correct' if correct else 'retry'
                criteria = [item + ('：符合' if correct else '：需回看') for item in exercise.criteria]
                feedback = ('回答正确。' if correct else '请回到知识点再核对。') + exercise.rationale
            view = Feedback(attempt_id=ident,exercise=body.exercise,knowledge_ids=[exercise.point_id],
                revealed=True,feedback=feedback,answer=body.answer,reference=exercise.reference,
                criteria=criteria,result=result,crime_id=lesson.crime.id)
            save(access,ident,lesson,'exercise',dict(request_hash=checksum,edition=course.version,
                 point_id=exercise.point_id,prompt=exercise.prompt,response=view.model_dump(mode='json')))
            return view
    raise ApiFailure('NOT_FOUND',404,'本课程版本没有该练习。')
