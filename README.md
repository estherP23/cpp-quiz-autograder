# cpp-quiz-autograder

[![ci](https://github.com/estherP23/cpp-quiz-autograder/actions/workflows/ci.yml/badge.svg)](https://github.com/estherP23/cpp-quiz-autograder/actions/workflows/ci.yml)

C++ 프로그래밍 수업 두 분반의 Canvas 퀴즈를 **한글(.hwp) 정답지 추출 → 답안 수집 → 컴파일·실행 채점 → 검토 리포트 → 점수 입력·검증**까지 처리하는 Python·Bash 도구입니다.

> A compile-and-run autograder for C++ quizzes on Canvas LMS: HWP answer-key extraction, forgiving per-function partial credit, review reports, and verified score upload. Standard library only.

## 만든 이유

C++ 수업 조교로 매주 두 분반(80여 명)의 퀴즈를 채점하면서 반복되는 문제가 있었습니다.

- 답안이 LMS 텍스트 상자에 붙여 넣은 **HTML**이라 줄 번호, `&lt;` 같은 엔티티가 섞여 그대로 컴파일되지 않음
- 학생마다 함수를 클래스 밖에 쓰기도, 클래스 안에 바로 쓰기도 하고, `main()`까지 함께 제출함
- 함수 하나의 **컴파일 오류·무한 루프·런타임 오류** 때문에 나머지 함수까지 확인할 수 없음
- 정답지가 한글(.hwp) 파일이라 실행 결과와 배점을 손으로 옮겨야 함
- Canvas API가 200을 돌려줘도 **점수가 실제로 반영되지 않은 경우**가 있음

이 도구는 그 과정을 정리한 것입니다. 사람이 하던 "후하게, 하지만 출력 기준으로" 채점하는 방식을 그대로 규칙으로 옮겼고, 최종 입력 전에는 항상 조교가 리포트를 검토하도록 했습니다.

## 동작 흐름

```mermaid
flowchart LR
    A[정답지 .hwp] -->|hwp| B[정답 코드·배점]
    B --> R[rubric.json + key.cpp]
    C[Canvas 퀴즈] -->|fetch| D[학생 답안 + roster]
    R --> E{grade}
    D --> E
    E -->|함수 추출 → 정답 프로그램에 끼워 넣기 → g++ 컴파일 → 실행| F[results.jsonl]
    F -->|report| G[results.csv · report.html]
    G -->|조교 검토 + overrides.json| H{upload}
    H -->|dry run → --yes → 재조회로 검증| C
```

| 단계 | 명령 | 하는 일 |
| --- | --- | --- |
| 정답지 | `python -m autograder hwp ex11.hwp` | HWP 5.x(OLE2 + deflate) 본문 텍스트를 외부 라이브러리 없이 추출 |
| 수집 | `python -m autograder fetch ...` | 분반별 답안과 학생 목록(`roster.json`)을 받음. 페이지네이션 처리 |
| 채점 | `python -m autograder grade ...` | 학생 함수만 정답 프로그램에 바꿔 넣고 컴파일·실행, 출력 줄별 배점으로 점수 계산 |
| 리포트 | `python -m autograder report ...` | 엑셀용 CSV(BOM 포함)와 검토용 HTML. 자주 틀린 항목 집계 |
| 입력 | `python -m autograder upload ...` | 기본은 dry run. `--yes`일 때만 전송하고, 다시 조회해 점수·상태를 대조한 뒤 어긋난 학생은 재전송 |
| 한 번에 | `bash scripts/grade_week.sh` | 설정 파일의 모든 분반에 대해 수집 → 채점 → 리포트 |

## 채점 방식

정답 프로그램(`key.cpp`)에서 학생이 구현해야 하는 함수를 표시해 둡니다.

```cpp
// @grade:add
Fraction Fraction::operator+(const Fraction& o) const
{
    return Fraction(num * o.den + o.num * den, den * o.den);
}
// @end
```

학생 답안에서 같은 함수의 정의를 찾아 이 부분만 바꿔 끼운 뒤 정답 프로그램의 `main()`을 실행하고, `rubric.json`의 **출력 줄(check)** 마다 기대값과 비교해 점수를 줍니다.

```json
{"id": "add", "label": "a + b", "line_prefix": "[1] a + b =", "expect": "5/6", "points": 2, "requires": ["add", "simplify"]}
```

조교가 손으로 채점할 때의 기준을 그대로 옮긴 규칙:

- **함수 단위로 격리** — 한 함수가 컴파일되지 않으면 그 함수만 오류로 기록하고 정답 버전으로 대신 넣어 나머지를 채점합니다.
- **연쇄 감점 방지** — 전체 실행에서 틀린 줄은 그 줄에 필요한 함수만 넣어 다시 실행합니다. 다른 함수의 무한 루프나 런타임 오류 때문에 점수를 잃지 않습니다.
- **출력 기준** — 공백 차이는 무시하고, 같은 줄에 디버그 출력이 붙어 있어도 기대값만 맞으면 정답입니다. 값이 여러 개 가능한 경우(예: `strcmp` 결과)는 `expect_regex`로 지정합니다.
- **답안 정리** — HTML 태그·엔티티, 편집기에서 복사된 줄 번호, 주석, `main()`을 제거하고, 클래스 안에 쓴 함수는 `Class::`를 붙여 밖으로 옮깁니다. 기본값 인자도 정리합니다.
- **자동 피드백** — 틀린 항목마다 "`a + b: 5/6 대신 2/5 출력`"처럼 짧은 문장을 만들고, 만점이면 코멘트를 비웁니다.
- **조교 판단 우선** — `overrides.json`에 적은 점수·피드백이 자동 점수보다 우선하며, 자동 점수는 `auto_score`로 남깁니다.

## 빠른 시작

필요한 것: Python 3.10+, g++ (추가 패키지 없음)

```bash
git clone https://github.com/estherP23/cpp-quiz-autograder.git
cd cpp-quiz-autograder

# 예제 퀴즈(가상의 답안 6개) 채점
python -m autograder grade  --rubric examples/fraction/rubric.json \
                            --submissions examples/fraction/submissions --out work/results.jsonl
python -m autograder report --results work/results.jsonl --out-dir work --title "예제 퀴즈"
open work/report.html
```

예제 답안에는 일부러 넣은 실수가 들어 있습니다: 부호 처리 누락, 잘못된 덧셈, 한 함수의 컴파일 오류, 무한 루프, 널 포인터 접근, HTML로 붙여 넣은 줄 번호 달린 답안.

### Canvas와 함께 쓰기

```bash
cp config/sections.example.json config/sections.json   # 분반별 course / assignment id 입력
export CANVAS_TOKEN=...                                 # 저장하지 말고 환경 변수로만
bash scripts/grade_week.sh config/sections.json rubrics/week11/rubric.json week11

# 리포트 검토 후 (먼저 dry run)
python -m autograder upload --results work/week11/section1/results.jsonl \
                            --roster  work/week11/section1/roster.json \
                            --overrides work/week11/section1/overrides.json
python -m autograder upload ... --yes
```

`fetch`는 퀴즈 문항 순서대로 `q1`, `q2`, ... 이름을 붙이므로 `rubric.json`의 문항 id도 같은 이름을 씁니다.

## 프로젝트 구조

```
autograder/
  hwp.py       HWP 5.x 텍스트 추출 (OLE2/CFB 파서 + HWPTAG_PARA_TEXT 디코딩)
  extract.py   답안 정리, 함수 정의 찾기(괄호 짝 맞추기), Class:: 보정
  grader.py    루브릭, 컴파일·실행 샌드박스(캐시, 시간 제한), 격리 재실행, 피드백
  canvas.py    Canvas Classic Quiz API (표준 라이브러리 urllib, 페이지네이션, XSSI 접두사 처리)
  report.py    CSV / HTML 리포트, 수동 수정(overrides)
  cli.py       명령줄 진입점
scripts/grade_week.sh   여러 분반을 한 번에 처리
examples/fraction/      예제 문제, 정답 프로그램, 루브릭, 가상의 학생 답안
tests/                  단위 테스트 + 가짜 Canvas 서버로 fetch → grade → upload 전체 흐름 테스트
```

## 테스트

```bash
pip install pytest
python -m pytest -q
```

GitHub Actions에서 Python 3.10 / 3.13으로 테스트하고, 예제 퀴즈를 채점한 리포트(`report.html`)를 artifact로 올립니다. Canvas 연동 테스트는 로컬에 띄운 가짜 서버로 페이지네이션, 미제출자 제외, dry run, "200을 돌려줬지만 반영되지 않은 입력"의 검출과 재전송까지 확인합니다.

## 개인정보

이 저장소에는 실제 수업의 문제, 학생 답안, 이름, 점수가 들어 있지 않습니다. 예제는 시연용으로 새로 만든 문제와 가상의 답안입니다. 채점 데이터가 저장되는 `work/`, `*.jsonl`, `roster.json`, `overrides.json`과 API 토큰은 `.gitignore`로 제외했습니다.

## License

MIT
