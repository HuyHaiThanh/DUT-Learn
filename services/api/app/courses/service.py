from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.assignments.models import Assignment
from app.auth.models import AuditEvent, User
from app.courses.locking import recheck_class_role
from app.courses.models import Class, ClassMember, Course, Lesson
from app.courses.schemas import ClassDetail, LessonCreate, LessonUpdate, LessonView, MyClassView
from app.deps import class_role
from app.errors import APIError
from app.materials.models import Material
from app.practice.models import PracticeQuestion
from app.tutor.models import ChatSession


def lock_lesson_write(db: Session, actor: User, lesson: Lesson) -> Lesson:
    current = db.scalar(
        select(Lesson)
        .where(Lesson.id == lesson.id)
        # FOR NO KEY UPDATE: FK checks of child inserts (practice, materials,
        # assignments) take FOR KEY SHARE on the lesson while holding the class.
        # FOR UPDATE here would wait-for-class against them and deadlock.
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if current is None:
        raise HTTPException(404)
    db.execute(select(Class.id).where(Class.id == current.class_id).with_for_update(key_share=True))
    recheck_class_role(db, actor, current.class_id)
    return current


def delete_lesson(db: Session, actor: User, lesson: Lesson) -> None:
    lesson = lock_lesson_write(db, actor, lesson)
    for model in (Material, Assignment, PracticeQuestion, ChatSession):
        if db.scalar(select(model.id).where(model.lesson_id == lesson.id).limit(1)) is not None:
            raise APIError(409, "lesson_in_use", "Bài học còn dữ liệu tham chiếu; không thể xóa.")
    db.add(
        AuditEvent(
            actor_id=actor.id,
            action="lesson.delete",
            target_type="lesson",
            target_id=lesson.id,
            detail={},
        )
    )
    db.delete(lesson)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise APIError(
            409, "lesson_in_use", "Bài học còn dữ liệu tham chiếu; không thể xóa."
        ) from None


def my_classes(db: Session, user: User) -> list[MyClassView]:
    rows = db.execute(
        select(Class, Course, ClassMember.role)
        .join(Course, Course.id == Class.course_id)
        .join(ClassMember, ClassMember.class_id == Class.id)
        .where(ClassMember.user_id == user.id, Class.status == "open")
        .order_by(Class.code, Class.id)
    )
    return [
        MyClassView(
            id=c.id,
            course_id=c.course_id,
            code=c.code,
            term=c.term,
            status=c.status,
            content_version=c.content_version,
            course_code=course.code,
            course_name=course.name,
            role=role,
        )
        for c, course, role in rows
    ]


def class_detail(db: Session, user: User, classroom: Class) -> ClassDetail:
    course = db.get(Course, classroom.course_id)
    assert course is not None
    # Re-read: the membership may have been removed or demoted after the dependency check.
    role = class_role(db, user, classroom.id)
    if role is None or (role == "student" and classroom.status != "open"):
        raise HTTPException(404)
    query = select(Lesson).where(Lesson.class_id == classroom.id)
    if role == "student":
        query = query.where(Lesson.is_published.is_(True))
    lessons = db.scalars(query.order_by(Lesson.position, Lesson.created_at, Lesson.id))
    return ClassDetail(
        id=classroom.id,
        course_id=classroom.course_id,
        code=classroom.code,
        term=classroom.term,
        status=classroom.status,
        content_version=classroom.content_version,
        course_code=course.code,
        course_name=course.name,
        role=role,
        lessons=[LessonView.model_validate(lesson) for lesson in lessons],
        lecturers=list(
            db.scalars(
                select(User.full_name)
                .join(ClassMember, ClassMember.user_id == User.id)
                .where(
                    ClassMember.class_id == classroom.id,
                    ClassMember.role == "lecturer",
                    User.is_active.is_(True),
                )
                .order_by(User.full_name)
            )
        ),
    )


def create_lesson(db: Session, actor: User, classroom: Class, data: LessonCreate) -> Lesson:
    # Serialize automatic positions for concurrent creates in the same class.
    db.scalar(select(Class).where(Class.id == classroom.id).with_for_update())
    recheck_class_role(db, actor, classroom.id)
    position = data.position
    if "position" not in data.model_fields_set:
        maximum = db.scalar(
            select(func.max(Lesson.position)).where(Lesson.class_id == classroom.id)
        )
        position = 0 if maximum is None else maximum + 1
    lesson = Lesson(class_id=classroom.id, title=data.title, position=position, is_published=False)
    db.add(lesson)
    db.flush()
    db.add(
        AuditEvent(
            actor_id=actor.id,
            action="lesson.create",
            target_type="lesson",
            target_id=lesson.id,
            detail={"title": lesson.title, "position": position, "is_published": False},
        )
    )
    db.commit()
    db.refresh(lesson)
    return lesson


def update_lesson(db: Session, actor: User, lesson: Lesson, data: LessonUpdate) -> Lesson:
    lesson = lock_lesson_write(db, actor, lesson)
    changes = {
        key: value
        for key, value in data.model_dump(exclude_unset=True).items()
        if getattr(lesson, key) != value
    }
    for key, value in changes.items():
        setattr(lesson, key, value)
    db.add(
        AuditEvent(
            actor_id=actor.id,
            action="lesson.update",
            target_type="lesson",
            target_id=lesson.id,
            detail=changes,
        )
    )
    db.commit()
    db.refresh(lesson)
    return lesson
