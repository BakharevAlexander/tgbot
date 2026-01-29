from aiogram.fsm.state import StatesGroup, State

class UserState(StatesGroup):
    choosing_tariff = State()
    waiting_for_receipt = State()
    in_support_chat = State()

class ManagerState(StatesGroup):
    replying_to_user = State()
