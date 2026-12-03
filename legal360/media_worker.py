from .app import app
from .media import run_once
if __name__=='__main__':
    print('Trabajo multimedia procesado' if run_once() else 'Sin trabajos disponibles')
