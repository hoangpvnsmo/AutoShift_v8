<script setup lang="ts">
import type { Job } from "../types";
defineProps<{ report: NonNullable<Job["report"]> }>();
const statuses: Record<string, string> = {
  OPTIMAL: "Tối ưu",
  FEASIBLE: "Có nghiệm",
  TIMEOUT_WITH_INCUMBENT: "Hết giờ, giữ nghiệm",
  UNKNOWN: "Chưa xác định",
  NOT_RUN: "Chưa chạy",
  INCOMPLETE: "Chưa chạy đủ",
};
function score(value?: number | null) {
  return value == null ? "—" : value.toLocaleString("vi-VN");
}
</script>
<template>
  <details v-if="report.stages?.length" class="objective-report">
    <summary>
      Chi tiết ưu tiên · {{ report.stages.length }} bước ·
      {{ statuses[report.solver_status || ""] || report.solver_status }}
    </summary>
    <p>
      Điểm phạt càng thấp càng tốt. Cột đầu là nghiệm hợp lệ khi bắt đầu giải
      chính. Các mục tiêu có thang điểm riêng.
    </p>
    <div class="scroll-report">
      <table>
        <thead>
          <tr>
            <th>Mục tiêu</th>
            <th>Đầu</th>
            <th>Cuối</th>
            <th>Giây</th>
            <th>Kết quả</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in report.stages" :key="s.scope + s.name">
            <td>
              <small v-if="s.scope">{{ s.scope }} · </small>{{ s.label }}
            </td>
            <td>{{ score(s.before) }}</td>
            <td>{{ score(s.after) }}</td>
            <td>{{ s.seconds }}</td>
            <td
              :class="{ warning: !['OPTIMAL', 'FEASIBLE'].includes(s.status) }"
            >
              {{ statuses[s.status] || s.status }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="report.limits?.edit_limit != null">
      Giới hạn sửa {{ report.limits.edit_limit }} ô.
    </p>
    <p>
      OR-Tools {{ report.solver_version }} ·
      {{ report.parameters?.workers }} luồng · Mã ngẫu nhiên
      {{ report.random_seed }}
      <span v-if="report.selected_seed"
        >· Nghiệm đầu {{ report.selected_seed }}</span
      >
    </p>
    <p v-if="report.baseline_hash">
      Mã đối chiếu lịch nền OT · {{ report.baseline_hash.slice(0, 16) }}
    </p>
  </details>
</template>
<style scoped>
.objective-report {
  padding: 14px 16px;
  border: 1px solid #d9e4ea;
  border-radius: 10px;
  margin: 12px 0;
  background: white;
  color: #183847;
  font-size: 13px;
  min-width: 0;
}
summary {
  cursor: pointer;
  font-weight: 650;
}
p {
  margin: 10px 0;
  font-size: 12px;
  color: #496071;
}
.scroll-report {
  overflow: auto;
  max-height: 330px;
}
table {
  width: 100%;
  border-collapse: collapse;
  white-space: nowrap;
  text-align: left;
  font-variant-numeric: tabular-nums;
}
th,
td {
  padding: 9px;
  border-bottom: 1px solid #e4ecf0;
}
th {
  top: 0;
  position: sticky;
  background: #edf5f6;
}
.warning {
  color: #99550e;
  font-weight: 600;
}
</style>
