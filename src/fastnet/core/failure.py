import random
import time


class FailureEngine:
    def retry(
        self,
        function,
        retries=3,
        delay=1,
        max_delay=30,
        backoff=2.0,
        jitter=0.0,
        retry_on=(Exception,),
    ):
        """Exécute function() jusqu'à réussite, avec backoff exponentiel.

        retries est le nombre TOTAL de tentatives (comme avant).
        """

        if retries < 1:
            raise ValueError("retries doit être un entier >= 1")

        last_error: BaseException = RuntimeError("aucune tentative")

        for attempt in range(retries):
            try:
                return function()

            except retry_on as error:
                last_error = error

                if attempt < retries - 1:
                    wait = min(delay * (backoff**attempt), max_delay)
                    if jitter:
                        wait += random.uniform(0, wait * jitter)
                    time.sleep(wait)

        raise last_error
