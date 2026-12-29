from concurrent.futures import ThreadPoolExecutor, as_completed


class ParallelDownloader:

    def __init__(self, workers=4):
        if workers < 1:
            raise ValueError("workers doit être >= 1")
        self.workers = workers

    def run(self, tasks, function, stop_event=None):
        """Exécute function(tache) sur plusieurs threads.

        Si une tâche échoue, stop_event est positionné (les autres
        workers n'entament pas de nouvelle tâche) et les tâches en
        attente sont annulées avant de propager l'erreur.
        """

        tasks = list(tasks)

        if not tasks:
            return []

        workers = max(1, min(self.workers, len(tasks)))

        with ThreadPoolExecutor(max_workers=workers) as executor:

            futures = [executor.submit(function, task) for task in tasks]
            results = []

            try:
                for future in as_completed(futures):
                    results.append(future.result())

            except Exception:
                if stop_event is not None:
                    stop_event.set()
                for future in futures:
                    future.cancel()
                raise

            return results
