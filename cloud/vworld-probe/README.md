# 서울 Cloud Run 브이월드 연결 테스트
이 컨테이너는 경기도 중개사무소 10건만 요청합니다. GitHub나 기존 DB에는 쓰지 않습니다. 인증키는 Secret Manager를 통해 환경변수 VWORLD_API_KEY로만 주입합니다. 성공 시 PASS, 전체 건수, 응답 건수, 표본의 자료기준일만 로그에 기록합니다.

Cloud Run Job 리전: asia-northeast3 (Seoul)
CPU: 1, memory: 512MiB, task count: 1, max retries: 0, task timeout: 120s.
자동 스케줄 없음. 연락처나 인증키는 로그에 출력하지 않습니다.
실행 전에 Cloud Run/빌드/Secret Manager 비용과 결제계정 설정을 확인하세요.
