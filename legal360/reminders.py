from .app import app
from .operations import reminder_once
if __name__=='__main__':
    print(f'Notificaciones internas creadas: {reminder_once()}')
