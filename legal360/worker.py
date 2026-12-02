"""Run one queued extraction. Deploy in a separate restricted process."""
from .app import app
from .processing import run_once
if __name__=='__main__':
    print('Trabajo procesado' if run_once() else 'Sin trabajo disponible')
