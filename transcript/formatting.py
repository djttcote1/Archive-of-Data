from transcript.calculations import GPAResult


def format_results(result: GPAResult) -> str:
    if not result.needed_hours:
        return (
            f"معدلك التراكمي: <b>{result.gpa:.3f}</b>\n\n"
            "للأسف، لا توجد ساعات كافية متبقية لرفع تقديرك الحالي."
        )

    highest_rank = list(result.needed_hours.keys())[-1]
    lines: list[str] = [
        f"معدلك التراكمي: <b>{result.gpa:.3f}</b>",
        f"أعلى تقدير يمكنك الوصول إليه: <b>{highest_rank}</b>\n",
    ]

    for target_rank, options in result.needed_hours.items():
        lines.append(f"<b>للحصول على تقدير ( {target_rank} ):</b>")
        sorted_options = sorted(options.items(), key=lambda item: item[1])

        for idx, (sub_rank, hours) in enumerate(sorted_options):
            prefix = "• " if idx == 0 else "• أو "
            hour_word = "ساعات" if 3 <= hours <= 10 else "ساعة"
            lines.append(f"{prefix}{hours} {hour_word} بتقدير {sub_rank}")

        lines.append(f"يجب ان لا يقل التقدير في باقي الساعات عن {target_rank}")
        lines.append("")

    return "\n".join(lines).strip()
