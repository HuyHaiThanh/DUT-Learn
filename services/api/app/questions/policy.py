"""Who may see a class question (UX5). Re-checked on every read."""

from sqlalchemy.orm import Session

from app.auth.models import User
from app.courses.models import Class
from app.deps import class_role
from app.questions.models import ClassQuestion


def viewer_role(db: Session, user: User, question: ClassQuestion) -> str | None:
    """`lecturer`, `author`, `student` (another student who may see it) or None."""
    role = class_role(db, user, question.class_id)
    if role is None:
        return None  # admin and non-members never read questions
    if role == "lecturer":
        return "lecturer"
    classroom = db.get(Class, question.class_id)
    if classroom is None or classroom.status != "open":
        return None
    if question.author_id == user.id:
        return "author"
    if question.visibility == "class" and not question.hidden:
        return "student"
    return None
