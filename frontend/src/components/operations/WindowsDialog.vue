<script setup lang="ts">
import { ref } from "vue";
import type { Index } from "../../types";
import { api } from "../../api";
import { state, notify } from "../../state";
import Modal from "../Modal.vue";
const props = defineProps<{ index: Index }>();
const emit = defineEmits(["close", "saved"]);
const months = Array.from(
  { length: 12 },
  (_, n) => state.year + "-" + String(n + 1).padStart(2, "0"),
);
const selected = ref<string[]>(item(state.month)?.live ? [] : [state.month]),
  deadline = ref(""),
  error = ref(""),
  busy = ref(false);
function item(month: string) {
  return props.index.months.find((m) => m.month === month);
}
async function save(opened: boolean) {
  busy.value = true;
  try {
    await api("/operations/windows", "PUT", {
      opened,
      months: selected.value,
      deadline: deadline.value || null,
    });
    emit("saved");
    notify("Đã cập nhật các tháng đăng ký.");
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <Modal title="Mở và đóng đăng ký" @close="emit('close')">
    <div class="op-months">
      <label v-for="month in months" :key="month" class="checkbox-line"
        ><input
          type="checkbox"
          :disabled="item(month)?.live"
          v-model="selected"
          :value="month"
        />{{ month }} ·
        {{
          item(month)?.live
            ? "Đã công bố"
            : item(month)?.opened
              ? "Đang mở"
              : "Đóng"
        }}
        {{ item(month)?.deadline || "" }}</label
      >
    </div>
    <label
      >Hạn đăng ký khi mở (tùy chọn)<input
        type="date"
        :min="index.today"
        v-model="deadline"
    /></label>
    <div v-if="error" class="error-message">{{ error }}</div>
    <div class="dialog-footer">
      <button
        :disabled="busy || !selected.length"
        class="button"
        @click="save(false)"
      >
        Đóng đăng ký</button
      ><button
        class="button primary"
        :disabled="busy || !selected.length"
        @click="save(true)"
      >
        Mở đăng ký
      </button>
    </div></Modal
  >
</template>
