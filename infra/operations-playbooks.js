/* Fixed bilingual guidance. Never treat imported text as an instruction. */
(function(root){
'use strict';
const rules={
 infrastructure_unavailable:['인프라 정보 미확인 또는 만료','Infrastructure data unavailable or expired','운영 요약을 다시 수집하고 시각을 확인하세요.','Collect a fresh operations report and verify timestamps.'],
 backup_unavailable:['백업 정보 미확인 또는 만료','Backup data unavailable or expired','백업 요약을 다시 수집하세요. 미확인을 성공으로 간주하지 마세요.','Collect a fresh backup summary; do not treat unknown as success.'],
 mcp_unavailable:['MCP 진단 미확인 또는 만료','MCP diagnostic unavailable or expired','일반 사용자 권한으로 로컬 진단을 다시 실행하세요.','Repeat local diagnostics as an unprivileged operator.'],
 http_failure:['HTTP 비정상 응답','Unexpected HTTP response','해당 서비스의 로컬 HTTP 응답과 컨테이너 로그를 확인하고 기존 서비스는 변경하지 마세요.','Check the affected local endpoint and container logs; leave other services unchanged.'],
 http_unknown:['HTTP 상태 미확인','HTTP status unknown','로컬 응답을 다시 확인하세요.','Recheck the local endpoint.'],
 container_unknown:['컨테이너 상태 미확인','Container state unknown','대상 컨테이너의 상태를 다시 수집하세요.','Recollect the target container state.'],
 container_stopped:['컨테이너 실행 이상','Container not running','상태와 종료 원인을 확인하고 승인된 복구 절차를 검토하세요.','Inspect state and exit evidence; review the approved recovery procedure.'],
 health_failure:['헬스체크 실패','Health check failed','헬스체크와 애플리케이션 로그를 비교하세요.','Compare health checks with application logs.'],
 health_unknown:['헬스체크 미확인','Health check unverified','헬스체크 설정과 결과를 확인하세요.','Inspect health check configuration and results.'],
 isolation_unknown:['격리 설정 미확인','Isolation setting unknown','설정 관측을 다시 수집하세요.','Recollect isolation settings.'],
 isolation_failure:['서비스 격리 설정 이상','Service isolation mismatch','승인된 배포 설정과 현재 설정을 비교하고 외부 공개를 금지하세요.','Compare with approved deployment settings and do not expose the service.'],
 release_unknown:['활성 버전 미확인','Active release unknown','릴리즈 메타데이터와 HTTP 무결성을 확인하세요.','Verify release metadata and HTTP integrity.'],
 ram_low:['가용 메모리 20% 이하','Available RAM at or below 20%','메모리 사용량 상위 프로세스와 제한을 확인하세요. 강제 종료하지 마세요.','Inspect memory consumers and limits; do not force-stop processes.'],
 disk_low:['디스크 사용률 임계치 도달','Disk usage threshold reached','사용률 70%부터 주의, 85%부터 경고입니다. 로그와 백업 사용량을 확인하세요.','Check logs and backup usage. Warning starts at 70%, high at 85%.'],
 disk_reserve:['디스크 여유 공간 2 GiB 미만','Disk free space below 2 GiB','신규 백업의 예약 용량과 파일시스템 여유 공간을 확인하세요.','Check the remaining filesystem space and capacity reserved for the next backup.'],
 load_high:['코어당 부하 증가','Elevated load per core','추가 표본으로 지속 여부와 I/O 대기를 확인하세요.','Collect more samples to check persistence and I/O wait.'],
 backup_full:['백업 한도 도달 — 신규 백업 차단, 수동 보관 계획 필요','Backup capacity full — new backups blocked; manual archival plan required','기존 백업을 보존하고 독립 검증된 보관 계획을 승인받으세요. 자동 삭제하지 마세요.','Preserve existing backups and approve an independently verified archival plan. Do not auto-delete.'],
 backup_near_full:['백업 슬롯 1개 남음 — 보관 계획 확인','One backup slot remaining — review archival plan','다음 백업 전에 보관 계획과 남은 슬롯을 확인하세요.','Review archival plans and remaining capacity before the next backup.'],
 backup_integrity:['백업 무결성 실패 관측','Backup integrity failure observed','해당 백업을 보존하고 원본과 독립 다이제스트를 확인하세요. 복구 대상으로 즉시 사용하지 마세요.','Preserve the set, inspect source and independent digest, and do not immediately restore it.'],
 backup_empty:['보관된 백업 없음','No retained backups','승인된 수동 백업 및 독립 복구 훈련 절차를 검토하세요.','Review approved manual backup and isolated drill procedures.'],
 backup_size_unknown:['백업 용량 미확인','Backup size unknown','백업 요약을 다시 확인하세요.','Recheck backup inventory summary.'],
 backup_bytes_limit:['백업 용량 한도 임박','Backup byte limit approaching','새 세트 예약 용량과 실제 여유 공간을 확인하세요.','Check reserved capacity for the next set and available disk.'],
 schedule_missed:['예정일의 예약 백업 영수증 누락','Scheduled backup receipt missing for its due date','03:30 KST 예약과 해당 날짜의 서비스 기록을 확인하세요.','Check the 03:30 KST timer and the service log for the due date.'],
 schedule_failure:['최근 예약 실행 기록에 오류 또는 한도 차단','Latest scheduled receipt reports failure or quota block','원인을 확인하고 승인 없이 백업 삭제 또는 강제 재실행하지 마세요.','Inspect the cause; do not delete backups or force a rerun without approval.'],
 schedule_running:['최근 기록이 실행 중 상태','Latest receipt is running','현재 서비스 상태와 실행 기록을 확인하세요. 과거 기록일 수 있습니다.','Check actual service state and receipt; this may be historical.'],
 schedule_stalled:['예약 백업 완료 영수증 지연','Scheduled backup completion receipt delayed','실행 중 기록과 같은 날짜의 서비스 종료 결과를 확인하세요.','Check the running receipt and service exit status for that date.'],
 rotation_not_ready:['다음 예약 백업의 용량 또는 잠금 상태 점검 필요','Next scheduled backup capacity or lock needs review','읽기 전용 순환 계획에서 활성 슬롯, 바이트 한도와 실행 중인 백업을 확인하세요.','Review active slots, byte limits and running backup state in the read-only rotation plan.'],
 rotation_coverage:['일간·주간·월간 보존 목표에 빈 구간 있음','Daily, weekly or monthly retention gaps','읽기 전용 순환 계획에서 보존 구간과 한도를 대조하세요.','Compare covered periods and capacity in the read-only rotation plan.'],
 mcp_failure:['MCP 호출 테스트 일부 실패','Some MCP probes failed','로컬 진단을 다시 실행하고 권한과 입력 요약을 확인하세요.','Repeat local diagnostics and inspect permissions and input summaries.']
};
root.OperationsPlaybooks=Object.freeze({get(id,en){const r=rules[id];if(!r)return null;return {title:r[en?1:0],action:r[en?3:2]}}});
})(globalThis);
