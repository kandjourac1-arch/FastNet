class AutoPilot:

    # L'état de santé est la seule source de vérité : un score 80
    # « excellent » ne peut plus être classé « balanced » à cause d'un
    # second seuil différent (85) dans l'autopilote.
    def choose_mode(self, health):

        status = health.get("status")

        if status is None:
            # Compatibilité avec un appel qui ne fournit que le score.
            score = health.get("score", 0)
            if score >= 85:
                return "performance"
            if score >= 60:
                return "balanced"
            return "eco"

        if status == "excellent":
            return "performance"

        if status == "good":
            return "balanced"

        # unstable, poor, offline -> mode économe
        return "eco"
