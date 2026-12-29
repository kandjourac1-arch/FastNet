"""Erreurs du téléchargement."""


class DownloadError(Exception):
    """Erreur de transfert ; réessayable sauf sous-classe contraire."""


class RangeUnsupported(DownloadError):
    """Le serveur n'honore pas Range : pas de parallélisme possible."""


class RemoteChanged(DownloadError):
    """Le fichier distant a changé pendant le transfert."""


class IntegrityError(DownloadError):
    """L'empreinte du fichier ne correspond pas à celle attendue."""


class DiskError(DownloadError):
    """Espace disque insuffisant ou écriture impossible."""


class Interrupted(DownloadError):
    """Arrêt demandé par l'utilisateur ; la progression est conservée."""
