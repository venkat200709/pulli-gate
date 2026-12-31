from opentelemetry import metrics

meter = metrics.get_meter("pulli")
QUICK = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)
SLOW = (0.1, 0.5, 1, 2.5, 5, 10, 20, 40, 80, 160, 320, 640)

answers = meter.create_histogram(
    "pulli.http.seconds", "s", "Time to answer a request", explicit_bucket_boundaries_advisory=QUICK
)
stages = meter.create_histogram(
    "pulli.stage.seconds", "s", "Time that a finished stage took", explicit_bucket_boundaries_advisory=SLOW
)
broken_stages = meter.create_counter("pulli.stage.failures", description="Stages that stopped with an error")
runs = meter.create_counter("pulli.runs.ended", description="Runs that a worker brought to an end")
tokens = meter.create_counter("pulli.model.tokens", description="Tokens read and written by the model")
price = meter.create_gauge("pulli.model.price", description="US dollars for a million tokens")
waiting = meter.create_gauge("pulli.jobs.waiting", description="Jobs that wait for a free worker")
oldest = meter.create_gauge("pulli.jobs.oldest", "s", "How long the oldest of them has waited")
failed = meter.create_gauge("pulli.jobs.failed", description="Jobs that gave up and wait for a person")
part_works = meter.create_gauge("pulli.part.works", description="1 when the last probe of this part succeeded")
backup_age = meter.create_gauge("pulli.backup.age", "s", "Age of the newest backup that was restored on trial")
disk_free = meter.create_gauge("pulli.disk.free", description="Share of the disk that is free")
