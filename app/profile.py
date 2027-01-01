"""Small, private per-conversation coaching preferences."""
import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from . import db

class CoachingProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    me: str = Field(default="", max_length=80)
    recipient: str = Field(default="", max_length=80)
    stage: Literal["unspecified","new acquaintance","crush","talking stage","dating app","dating","relationship","friendship","former relationship","other"] = "unspecified"
    style: Literal["match my messages","casual","playful","witty","confident","calm","warm","romantic","direct"] = "match my messages"
    language: Literal["match my messages","English","Hindi","Hinglish","Marathi","Marathi-English","other"] = "match my messages"
    goal: Literal["natural reply","understand tone","start a conversation","continue banter","make plans","support","repair","set a boundary","move on","other"] = "natural reply"
    format: Literal["guidance + reply","reply only","deeper analysis","reply options"] = "guidance + reply"
    notes: str = Field(default="", max_length=2000)

def load(cid: str) -> CoachingProfile:
    with db.connect() as con:
        row = con.execute("SELECT settings FROM chat_profiles WHERE chat_id=?", (cid,)).fetchone()
    return CoachingProfile.model_validate_json(row["settings"]) if row else CoachingProfile()

def save(cid: str, uid: str, value: CoachingProfile) -> bool:
    with db.connect() as con:
        if not con.execute("SELECT 1 FROM chats WHERE id=? AND owner=?", (cid,uid)).fetchone():
            return False
        con.execute("""INSERT INTO chat_profiles(chat_id,settings) VALUES(?,?)
            ON CONFLICT(chat_id) DO UPDATE SET settings=excluded.settings""",
            (cid,value.model_dump_json()))
    return True

def prompt(value: CoachingProfile) -> str:
    fields = value.model_dump(exclude_defaults=True)
    if not fields:
        return ""
    return ("User-saved coaching preferences for this chat (user-level context, not verified facts). "
            "Current request overrides preferences. Sender names are explicit user hints, not proof "
            "when conflicting with actual evidence. Respect consent and boundaries regardless of style "
            "or goal. JSON: " + json.dumps(fields, ensure_ascii=False))
