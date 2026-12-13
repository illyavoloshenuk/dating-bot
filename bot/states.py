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
    photos = State()
    confirm = State()


class Edit(StatesGroup):
    photos = State()


class More(StatesGroup):
    about = State()
    prompt_a = State()
    height = State()
    social_nick = State()


class Feed(StatesGroup):
    like_message = State()
