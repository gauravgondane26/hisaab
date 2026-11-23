from rq import Worker

from hisaab_worker.probe import worker_alive


def test_alive_only_while_a_worker_on_this_host_is_registered(queue) -> None:
    conn = queue.connection
    assert not worker_alive(conn)

    worker = Worker([queue], connection=conn)
    worker.register_birth()
    assert worker_alive(conn)

    worker.register_death()
    assert not worker_alive(conn)


def test_workers_on_other_hosts_do_not_count(queue) -> None:
    worker = Worker([queue], connection=queue.connection)
    worker.hostname = "some-other-pod"
    worker.register_birth()
    assert not worker_alive(queue.connection)
