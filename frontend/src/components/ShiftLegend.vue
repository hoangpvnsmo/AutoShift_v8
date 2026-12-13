<script setup lang="ts">
import { roleLabels } from "../state";
</script>

<template>
  <div
    class="shift-legend"
    aria-label="Chú giải mã ca, nhóm điều độ viên và màu ngày"
  >
    <span class="muted">1 · Đêm / 2 · Ngày / 3 · Chiều</span>
    <span class="staff-leader">Phụ trách</span>
    <span class="staff-shift">{{ roleLabels.SHIFT }}</span>
    <span class="staff-admin">{{ roleLabels.ADMIN }}</span>
    <span class="weekend">Cuối tuần</span>
    <span class="holiday">Lễ (ngày/thứ)</span>
    <span class="muted">Trống = OFF</span>
  </div>
</template>
