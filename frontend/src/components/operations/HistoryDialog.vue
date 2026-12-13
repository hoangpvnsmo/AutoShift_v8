<script setup lang="ts">
import type { Board } from "../../types";
import { admin, dateText } from "../../state";
import Modal from "../Modal.vue";
import ChangeList from "./ChangeList.vue";
defineProps<{ board: Board; canSwap: boolean }>();
const emit = defineEmits<{ close: []; undo: [id: number] }>();
</script>
<template>
  <Modal title="Lịch sử tháng" wide @close="emit('close')">
    <p v-if="!board.history.length">Chưa có thay đổi.</p>
    <div v-for="(event, n) in board.history" :key="event.id" class="op-entry">
      <b>{{ event.action }}</b> · {{ event.actor }} ·
      {{ dateText(event.stamp) }}
      <a
        v-if="admin && event.filename"
        class="button"
        :href="'/api/operations/' + board.month + '/files/' + event.id"
        >{{ event.filename }}</a
      >
      <button
        v-if="
          n === 0 &&
          admin &&
          canSwap &&
          ['Đổi ca', 'Đổi ca đã xác nhận', 'Sửa lịch'].includes(event.action)
        "
        class="button"
        @click="emit('undo', event.id)"
      >
        Hoàn tác
      </button>
      <ChangeList
        v-if="event.changes.length"
        :items="event.changes"
        :board="board"
      />
    </div>
  </Modal>
</template>
