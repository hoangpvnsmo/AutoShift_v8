<script setup lang="ts">
import { codeText } from "../../state";
import type { Board, Change } from "../../types";
defineProps<{ board: Board; items: Change[] }>();
</script>
<template>
  <div class="op-changes">
    <div v-for="x in items" :key="x.day + ':' + x.employee_id">
      <span
        >{{ x.day.split("-").reverse().join("/") }} ·
        {{
          board.employees.find((p) => p.id === x.employee_id)?.name ||
          x.employee_id
        }}</span
      ><b>{{ codeText(x.old) || "OFF" }} → {{ codeText(x.code) || "OFF" }}</b>
    </div>
  </div>
</template>
