EMOJIS: tuple[str, ...] = tuple(
    "🦋🐶🐹🐰🐟🐬🐋🌴🌱🌿🍀🪴🍁🍄🪸🌾"
    "💐🌷🌹🌺🌸🌼🌻🌝🌟💫🔥🌈🍎🍉🍓🍒"
    "🍡🎂🍭🍬🎊🎉🎁🧡💛💚🩵💙💜🤍"
)

MAIN_MENU_BUTTON = "القائمة الرئيسية"
CONFIRM_SEND_BUTTON = "نعم"

WELCOME_MSG = (
    "مرحباً بك في بوت الداتا\n"
    "هذا البوت يساعدك في الوصول للمحاضرات والكتب والسكاشن بسهولة."
)
OPEN_MENU_MSG = "اختار من القائمة التالية:"
MSG_SENT = "تم إرسال الرسالة إلى الادمن."
NO_DATA_EXIST_MSG = "عفوا لا يوجد اي محتوى عن هذا العنصر"
SEND_MSG_TO_ADMIN = "هل تريد ارسال الرسالة للادمن؟"

SEND_TRANSCRIPT_PROMPT = (
    "ارسل السجل الدراسي الخاص بك.\n"
    "في حالة حدث اي خطأ يمكنك الرجوع للحالة الطبيعية عن طريق ارسال /start"
)
NO_FILE_SENT_MSG = "عفواً، لم تقم بإرسال أي ملف. الرجاء إرسال السجل الدراسي."
NOT_PDF_MSG = "عفواً، صيغة الملف ليست PDF. الرجاء إرسال السجل الدراسي بصيغة PDF."
DOWNLOAD_FAILED_MSG = "عفواً، حدث خطأ أثناء تنزيل الملف.\nالرجاء إرسال الملف مرة أخرى."
INVALID_TRANSCRIPT_MSG = (
    "عفواً، الملف الذي أرسلته ليس السجل الدراسي الخاص بكلية العلوم - جامعة سوهاج.\n"
    "الرجاء إرسال السجل الصحيح."
)
TRANSCRIPT_ERROR_MSG = "عفوا لقد حدث خطأ ما، سيتم إصلاح الخطأ وإرسال النتيجة مرة أخرى بعد إصلاح الخطأ إن شاء الله."
ADMIN_TRANSCRIPT_ERROR_MSG = "الملف ده حصل معاه مشكلة في التنظيف"

STOP_COMMAND = "/stop"

ADD_SUBJECT_CHOOSE_PROMPT = (
    "📚 <b>وضع التطوع وإضافة المقررات:</b>\n"
    "من فضلك اضغط الآن من القائمة بالأسفل على اسم المادة التي تريد رفع ملفات لها."
)
ADD_SUBJECT_INVALID_MENU = (
    "عفواً، يجب أن تكون واقفاً في قائمة المواد الخاصة بالترم لتتمكن من استخدام أمر /add_subject.\n"
    "تصفح القائمة أولاً حتى تصل لمواد الترم ثم أرسل الأمر مجدداً."
)
UPLOADING_FILES_INSTRUCTIONS = (
    "أنت الآن في وضع رفع الملفات لمادة: <b>{subject_name}</b> ({course_code})\n\n"
    "• أرسل الملفات والمقررات واحداً تلو الآخر.\n"
    "• عند الانتهاء، اضغط على <b>{stop_command}</b> لإرسالها للمراجعة.\n"
    "• يمكنك إرسال /start في أي وقت للإلغاء والعودة للقائمة الرئيسية."
)
SUBMISSION_COMPLETE_MSG = (
    "✅ تم استلام مساهمتك بنجاح!\n"
    "سيتم مراجعة الملفات ونشرها في القناة وإتاحتها لزملائك قريباً إن شاء الله.\n"
    "شكراً جزيلاً لدعمك ومساهمتك! 🌹"
)

APPROVE_SUBMISSION_BUTTON = "✅ قبول ونشر"
REJECT_SUBMISSION_BUTTON = "❌ رفض"

ADMIN_SUBMISSION_CAPTION = (
    "📥 <b>طلب مساهمة جديد</b>\n\n"
    "• <b>المادة:</b> {subject_name} (<code>{course_code}</code>)\n"
    "• <b>المرسل:</b> {sender_name} (@{username})\n"
    "• <b>Chat ID:</b> <code>{chat_id}</code>\n"
    "• <b>رقم الطلب:</b> #{submission_id}"
)

SUBMISSION_APPROVED_ADMIN_TEXT = "✅ تم القبول والنشر في القناة."
SUBMISSION_REJECTED_ADMIN_TEXT = "❌ تم رفض هذا الملف."

SUBMISSION_APPROVED_USER_NOTIFICATION = (
    "🎉 <b>بشرى سارة!</b>\n\n"
    "تمت مراجعة وقبول الملف الذي أرسلته"
    "شكراً لمساهمتك وجزاك الله خيراً! 🤍"
)

ADMIN_REPLY_SENT = "تم إرسال الرد إلى المستخدم ✅"
ADMIN_REPLY_FAILED = "تعذر إرسال الرد إلى المستخدم ❌"

BROADCAST_PROMPT = (
    "أرسل الآن الرسالة التي تريد إرسالها لجميع المستخدمين (نص، صورة، ملف، فيديو، إلخ).\n"
    "للإلغاء أرسل /start."
)
BROADCAST_CONFIRM_PROMPT = "هل تريد إرسال هذه الرسالة إلى <b>{count}</b> مستخدم؟"
BROADCAST_CONFIRM_BUTTON = "✅ إرسال للجميع"
BROADCAST_CANCEL_BUTTON = "❌ إلغاء"
BROADCAST_CANCELLED_MSG = "تم إلغاء الإرسال الجماعي."
BROADCAST_NO_USERS_MSG = "لا يوجد مستخدمون لإرسال الرسالة إليهم."
BROADCAST_DONE_MSG = (
    "📢 تم الانتهاء من الإرسال الجماعي:\n"
    "• الإجمالي: {total}\n"
    "• تم الإرسال: {sent}\n"
    "• فشل الإرسال: {failed}"
)

RESET_ALL_CONFIRM_PROMPT = (
    "هل تريد إعادة ضبط جميع المستخدمين (<b>{count}</b> مستخدم) "
    "وإرسال القائمة الرئيسية لهم؟"
)
RESET_ALL_CONFIRM_BUTTON = "✅ إعادة ضبط الجميع"
RESET_ALL_CANCEL_BUTTON = "❌ إلغاء"
RESET_ALL_CANCELLED_MSG = "تم إلغاء إعادة الضبط الجماعي."
RESET_ALL_DONE_MSG = (
    "🔄 تم إعادة ضبط جميع المستخدمين وإرسال القائمة الرئيسية:\n"
    "• الإجمالي: {total}\n"
    "• تم الإرسال: {sent}\n"
    "• فشل الإرسال: {failed}"
)
