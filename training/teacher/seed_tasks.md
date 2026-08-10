# Teacher Batch #1 — Seed Tasks (50)

- single-tool: 30 · multi-step (2-4 tools): 15 · info-only (no tool): 5
- skill branches: {'productivity': 11, 'content-creative': 3, 'learning': 3, 'communication': 4, 'expert-knowledge': 3, 'development': 2, 'travel-local': 1, 'system-control': 11, 'information': 3, 'meta': 4, 'entertainment': 2, 'health-wellness': 1, 'security-privacy': 1, 'money-ops': 1}
- distinct tools exercised: 34

| id | skill | prompt | expected tools | setup |
|----|-------|--------|----------------|-------|
| t01 | productivity/notes | Jot down a note that the garage code is 4417. | note_add |  |
| t02 | productivity/notes | Read me back my notes. | note_read | seed |
| t03 | productivity/tasks | Add finishing the quarterly report to my to-do list. | task_add |  |
| t04 | productivity/tasks | What's on my to-do list? | task_list | seed |
| t05 | productivity/tasks | Mark the quarterly report task as done. | task_done | seed |
| t06 | productivity/reminders | Remind me to call the dentist tomorrow morning. | reminder_add |  |
| t07 | productivity/reminders | What reminders do I have set? | reminder_list | seed |
| t08 | content-creative/journal | Add to my journal that tonight's training run finished cleanly. | journal_add |  |
| t09 | content-creative/journal | Read back my journal. | journal_read | seed |
| t10 | learning/flashcards | Make a flashcard: the capital of Australia is Canberra. | flashcard_add |  |
| t11 | learning/flashcards | Quiz me with one of my flashcards. | flashcard_quiz | seed |
| t12 | communication/contacts | Save a contact: Sarah Kim, her email is sarah@example.com. | contact_add |  |
| t13 | communication/contacts | What's Sarah Kim's email address? | contact_lookup | seed |
| t14 | expert-knowledge/math | What's 18 percent of 240? | calculate |  |
| t15 | development/regex | Does the pattern \d{3}-\d{4} match the string 555-1234? | regex_test |  |
| t16 | travel-local/units | How many kilometers is 5 miles? | calculate |  |
| t17 | system-control/telemetry | How's the system doing right now — CPU and memory? | system_stats |  |
| t18 | system-control/telemetry | What's the GPU up to? | gpu_status |  |
| t19 | information/network | What's my local IP address? | network_info |  |
| t20 | system-control/processes | What processes are running right now? | process_list |  |
| t21 | system-control/clipboard | What's on my clipboard? | clipboard_read |  |
| t22 | system-control/files | List the files in the current folder. | folder_list | files |
| t23 | system-control/files | Read me what's in notes.txt. | file_read | files |
| t24 | information/memory | What do I know about the garage code? | vault_recall, vault_search | seed |
| t25 | meta/skills | What can you help me with around scheduling? | skill_list |  |
| t26 | meta/health | Run a self check and tell me if you're healthy. | self_check |  |
| t27 | meta/usage | How much have I spent on you lately? | usage_report |  |
| t28 | meta/dispatch | Are any background jobs running? | dispatch_status |  |
| t29 | system-control/apps | Open Notepad for me. | app_open |  |
| t30 | system-control/windows | What windows do I have open? | window_list |  |
| t31 | entertainment/streaming | Switch OBS to the Game scene. | obs_scene |  |
| t32 | health-wellness/info | What's a normal resting heart rate for an adult? | (info-only) |  |
| t33 | expert-knowledge/history | Who was the first person to reach the South Pole? | (info-only) |  |
| t34 | expert-knowledge/science | In one sentence, why is the sky blue? | (info-only) |  |
| t35 | security-privacy/info | What makes a password strong? | (info-only) |  |
| t36 | money-ops/info | What's the basic difference between a Roth and a traditional IRA? | (info-only) |  |
| t37 | productivity/notes+tasks | Note that the client wants the logo bigger, and add a task to redo the logo. | note_add, task_add |  |
| t38 | productivity/reminders+tasks | Remind me to submit taxes on Friday, and add it to my to-do list too. | reminder_add, task_add |  |
| t39 | system-control/files | List the files here, then read the readme to me. | folder_list, file_read | files |
| t40 | productivity/math+notes | Work out a 15 percent tip on 86 dollars and jot the total down in a note. | calculate, note_add |  |
| t41 | content-creative/journal+tasks | Journal that I felt behind today, and add a task to plan tomorrow morning. | journal_add, task_add |  |
| t42 | communication/contacts+reminders | Save a contact for Dr. Lee at lee@clinic.com, and remind me to book an appointment. | contact_add, reminder_add |  |
| t43 | system-control/telemetry | Give me a full rundown — CPU and memory, and what the GPU is doing. | system_stats, gpu_status |  |
| t44 | learning/flashcards | Add a flashcard that photosynthesis makes glucose, then quiz me. | flashcard_add, flashcard_quiz |  |
| t45 | productivity/tasks | Add 'water the plants' to my list, then read me the whole list. | task_add, task_list |  |
| t46 | development/regex+notes | Check whether \w+@\w+ matches bob@site, then note the result. | regex_test, note_add |  |
| t47 | information/memory | Find my note about the garage and read it back to me. | vault_search, vault_read, vault_recall | seed |
| t48 | system-control/files+notes | List the files here, read todo.txt, and note how many lines it has. | folder_list, file_read, note_add | files |
| t49 | communication/contacts+reminders | Look up Sarah's email, then remind me to send her the deck. | contact_lookup, reminder_add | seed |
| t50 | entertainment/streaming | Start streaming, switch to the Game scene, then stop the stream. | obs_start_stream, obs_scene, obs_stop_stream |  |
