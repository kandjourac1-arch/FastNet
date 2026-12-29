from .network import NetworkEngine
from .health import HealthEngine
from .autopilot import AutoPilot


class FastNetEngine:

    def __init__(self, network=None, health=None, autopilot=None):
        self.network = network or NetworkEngine()
        self.health = health or HealthEngine()
        self.autopilot = autopilot or AutoPilot()

    def diagnose(self):

        network = self.network.measure()
        health = self.health.evaluate(network)
        mode = self.autopilot.choose_mode(health)

        return {
            "network": network,
            "health": health,
            "mode": mode
        }

    def close(self):
        self.network.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
