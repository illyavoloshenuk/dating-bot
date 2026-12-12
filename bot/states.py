from aiogram.fsm.state import State, StatesGroup


class Reg(StatesGroup):
    name = State()
    age = State()
    gender = State()
    looking_for = State()
    goal = State()
    city = State()
    languages = State()
    interests = State()
    lifestyle = State()
    about = State()
    prompt_q = State()
    prompt_a = State()
    socials = State()
    social_nick = State()
    photos = State()
    confirm = State()


class Edit(StatesGroup):
    photos = State()
    about = State()


class Feed(StatesGroup):
    like_message = State()
