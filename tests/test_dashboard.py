from quant_agent.storage import Store
from quant_agent.market.full_market import FullMarketCollector


def test_overview_counts_symbols_without_double_counting_adjustments(tmp_path):
    store = Store(tmp_path / 'dashboard.db')
    assert store.dashboard_overview()['market']['symbols'] == 0
    store.upsert_market_bars('600000', 'none', 'test', [{'date': '2026-12-01', 'close': 10}, {'date': '2026-12-02', 'close': 11}])
    store.upsert_market_bars('600000', 'qfq', 'test', [{'date': '2026-12-03', 'close': 9}])
    store.upsert_market_bars('000001', 'none', 'test', [{'date': '2026-12-01', 'close': 12}])
    for index in range(25):
        store.create_run(str(index), {'symbol': 'SPY'})
    store.finish_run('24', {'strategy': {'total_return': .1}}, {'equity_curve': [{'date': '2026-12-01'}]})
    overview = store.dashboard_overview()
    assert overview['market']['symbols'] == 2
    assert overview['market']['bars'] == 3
    assert overview['market']['latest_trade_date'] == '2026-12-02'
    assert overview['run_count'] == 25
    assert len(overview['runs']) == 20
    assert overview['runs'][0]['run_id'] == '24'
    assert 'equity_curve' not in overview['runs'][0]


def test_collection_summaries_are_bounded_and_omit_large_payloads(tmp_path):
    collector = FullMarketCollector(export_dir=tmp_path)
    try:
        collector.jobs = {str(i): {'job_id': str(i), 'created_at': f'2026-12-01T00:{i:02}:00', 'status': 'completed', 'total': 1, 'completed': 1, 'succeeded': 1, 'failed': 0, 'results': {'600000': {}}, 'universe': ['600000']} for i in range(25)}
        summaries = collector.summaries()
        assert summaries['total'] == 25
        assert len(summaries['items']) == 20
        assert summaries['items'][0]['job_id'] == '24'
        assert 'results' not in summaries['items'][0] and 'universe' not in summaries['items'][0]
        summaries['items'][0]['status'] = 'changed'
        assert collector.jobs['24']['status'] == 'completed'
    finally:
        collector.pool.shutdown(wait=True)
