import shutil

def disk_info(path="."):

    total, used, free = shutil.disk_usage(path)

    return {
        "total": total,
        "used": used,
        "free": free
    }
