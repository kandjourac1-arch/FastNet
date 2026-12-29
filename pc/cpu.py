import os

def cpu_info():

    return {
        "cores": os.cpu_count() or 1
    }
