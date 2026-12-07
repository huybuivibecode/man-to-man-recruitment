from app.services.recruitment_catalog_service import discovery_message, select_jobs_for_location


def _company(code: str, name: str, city: str, zone: str) -> dict:
    return {
        "id": f"company-{code}",
        "company_code": code,
        "company_name": name,
        "short_name": name,
        "job_openings": [{
            "id": f"job-{code}",
            "job_title": "Nhân viên sản xuất",
            "status": "open",
            "recruitment_locations": {
                "city": city,
                "province": city,
                "district": None,
                "industrial_zone": zone,
            },
        }],
    }


def test_city_rule_keeps_every_matching_company_including_legacy_companies() -> None:
    catalog = [
        _company("thuan-phuoc", "Thuận Phước", "Đà Nẵng", "KCN Thủy sản Thọ Quang"),
        _company("foxlink", "Foxlink", "Đà Nẵng", "Khu Công nghệ cao Đà Nẵng"),
        _company("baller", "Baller Headwear", "Đà Nẵng", "KCN Hòa Khánh"),
        _company("murata", "Murata", "Đà Nẵng", "KCN Hòa Khánh"),
        _company("daiwa", "Daiwa", "Đà Nẵng", "KCN Hòa Khánh"),
        _company("goertek", "Goertek", "Bắc Ninh", "KCN Quế Võ"),
    ]

    selection = select_jobs_for_location("Tôi muốn tìm việc ở Đà Nẵng", catalog)
    message = discovery_message(selection)

    assert selection.total_jobs == 5
    assert {item["company"]["company_code"] for item in selection.matched_jobs} == {
        "thuan-phuoc", "foxlink", "baller", "murata", "daiwa"
    }
    assert message is not None
    heading, jobs, question = message.split("\n\n")
    assert heading == "Tại Đà Nẵng hiện có:"
    assert jobs.splitlines() == [
        "• Baller Headwear (Nhân viên sản xuất – KCN Hòa Khánh)",
        "• Daiwa (Nhân viên sản xuất – KCN Hòa Khánh)",
        "• Foxlink (Nhân viên sản xuất – Khu Công nghệ cao Đà Nẵng)",
        "• Murata (Nhân viên sản xuất – KCN Hòa Khánh)",
        "• Thuận Phước (Nhân viên sản xuất – KCN Thủy sản Thọ Quang)",
    ]
    assert question == "Bạn muốn tìm hiểu công việc nào ạ?"


def test_discovery_keeps_remaining_job_count_separate_from_the_follow_up() -> None:
    catalog = [
        _company("murata", "Murata", "Đà Nẵng", "KCN Hòa Khánh"),
        _company("daiwa", "Daiwa", "Đà Nẵng", "KCN Hòa Khánh"),
    ]
    selection = select_jobs_for_location("Đà Nẵng", catalog)

    assert discovery_message(selection, limit=1) == (
        "Tại Đà Nẵng hiện có:\n\n"
        "• Daiwa (Nhân viên sản xuất – KCN Hòa Khánh)\n\n"
        "Ngoài ra còn 1 công việc khác trong khu vực.\n\n"
        "Bạn muốn tìm hiểu công việc nào ạ?"
    )


def test_exact_industrial_zone_takes_priority_over_city_wide_results() -> None:
    catalog = [
        _company("murata", "Murata", "Đà Nẵng", "KCN Hòa Khánh"),
        _company("foxlink", "Foxlink", "Đà Nẵng", "Khu Công nghệ cao Đà Nẵng"),
    ]

    selection = select_jobs_for_location("Việc ở KCN Hòa Khánh, Đà Nẵng", catalog)

    assert selection.location_label == "KCN Hòa Khánh"
    assert [item["company"]["company_code"] for item in selection.matched_jobs] == ["murata"]


def test_rejected_job_is_not_proactively_suggested() -> None:
    catalog = [_company("murata", "Murata", "Đà Nẵng", "KCN Hòa Khánh")]
    selection = select_jobs_for_location(
        "Tôi muốn tìm việc ở Đà Nẵng",
        catalog,
        [{"job_opening_id": "job-murata", "interest_status": "rejected_by_candidate"}],
    )

    assert selection.total_jobs == 0
