class HealthEngine:

    # Seuils de score -> état. L'autopilote et le daemon s'appuient sur
    # cet état pour choisir le mode : les trois barèmes sont alignés.
    EXCELLENT = 85
    GOOD = 60
    UNSTABLE = 40

    def evaluate(self, network):

        if not network.get("online"):
            return {
                "status": "offline",
                "score": 0
            }

        latency = network.get("latency")
        jitter = network.get("jitter") or 0
        packet_loss = network.get("packet_loss") or 0

        score = 100

        if latency is None:
            score -= 60
        else:
            if latency > 100:
                score -= 15
            if latency > 250:
                score -= 20
            if latency > 500:
                score -= 25
            if latency > 1000:
                score -= 15

        if jitter > 30:
            score -= 10
        if jitter > 80:
            score -= 15
        if jitter > 250:
            score -= 10

        if packet_loss > 5:
            score -= 10
        if packet_loss > 15:
            score -= 15
        if packet_loss > 40:
            score -= 20

        score = max(0, min(100, int(round(score))))

        if score >= self.EXCELLENT:
            status = "excellent"
        elif score >= self.GOOD:
            status = "good"
        elif score >= self.UNSTABLE:
            status = "unstable"
        else:
            status = "poor"

        return {
            "status": status,
            "score": score
        }
