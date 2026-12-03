from .app import app
from .ai_engine import run_once
if __name__=='__main__':
    print('Trabajo IA procesado' if run_once() else 'Sin trabajo IA disponible')
