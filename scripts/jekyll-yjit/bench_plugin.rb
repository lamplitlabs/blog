# frozen_string_literal: true

# Copied into the scratch site's _plugins/ by bench.py. It is present in EVERY
# arm, so every arm has the same files and the same Jekyll configuration; only
# environment variables differ.
#
#   BENCH_ENABLE=plugin|render  call RubyVM::YJIT.enable at that point
#   BENCH_OUT=file              write phase times (and YJIT stats) as JSON

require "json"

module BenchYjit
  PHASES = {}

  def self.enable_at(point)
    RubyVM::YJIT.enable if ENV["BENCH_ENABLE"] == point
  end

  module Timing
    %i[reset read generate render cleanup write].each do |phase|
      define_method(phase) do
        BenchYjit.enable_at("render") if phase == :render
        t = Process.clock_gettime(Process::CLOCK_PROCESS_CPUTIME_ID)
        result = super()
        PHASES[phase] = Process.clock_gettime(Process::CLOCK_PROCESS_CPUTIME_ID) - t
        result
      end
    end
  end
end

BenchYjit.enable_at("plugin")
Jekyll::Site.prepend(BenchYjit::Timing)

at_exit do
  if (out = ENV["BENCH_OUT"])
    stats = RubyVM::YJIT.enabled? ? RubyVM::YJIT.runtime_stats : {}
    keep = %i[ratio_in_yjit compile_time_ns compiled_iseq_count cold_iseq_entry
              code_region_size yjit_alloc_size inline_code_size outlined_code_size
              yjit_insns_count vm_insns_count side_exit_count code_gc_count]
    File.write(out, JSON.generate(
      yjit: RubyVM::YJIT.enabled?, ruby: RUBY_DESCRIPTION,
      phases: BenchYjit::PHASES, stats: stats.slice(*keep)
    ))
  end
end
